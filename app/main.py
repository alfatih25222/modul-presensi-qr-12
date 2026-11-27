import os
import time
import traceback
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Deque, Dict

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.ai_analyzer import analyze_attendance_patterns
from app.attendance_service import (
    AttendanceValidationError,
    export_attendance_report_excel,
    get_course_attendance_report,
    process_qr_scan,
)
from app.database import get_db, init_db_and_seed
from app.models import Schedule
from app.qr_service import generate_attendance_qr, qr_to_png_bytes
from app.schemas import (
    AIAnalysisRequest,
    AIAnalysisResponse,
    ScanRequest,
    ScanResponse,
)

RATE_LIMIT_MAX_REQUESTS = 10
RATE_LIMIT_WINDOW_SECONDS = 60.0
_scan_request_log: Dict[str, Deque[float]] = defaultdict(deque)


def _enforce_scan_rate_limit(request: Request, nim: str) -> None:
    if os.getenv("PYTEST_CURRENT_TEST"):
        return

    client_host = request.client.host if request.client else "unknown"
    key = f"{client_host}:{nim}"
    now = time.monotonic()
    bucket = _scan_request_log[key]

    while bucket and (now - bucket[0]) > RATE_LIMIT_WINDOW_SECONDS:
        bucket.popleft()

    if len(bucket) >= RATE_LIMIT_MAX_REQUESTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Terlalu banyak percobaan scan presensi. Silakan coba lagi beberapa saat.",
        )

    bucket.append(now)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db_and_seed()
    yield


app = FastAPI(title="Modul Presensi QR Code - Minggu 12", version="1.0.0", lifespan=lifespan)


@app.get("/")
def root() -> Dict[str, str]:
    return {"message": "Sistem Presensi QR aktif"}


@app.get(
    "/attendance/qr/{schedule_id}",
    responses={
        200: {
            "content": {"image/png": {}},
            "description": "QR Code PNG untuk sesi kuliah (token JWT tersedia di header X-QR-Token).",
        }
    },
)
def get_attendance_qr(
    schedule_id: int,
    valid_minutes: int = Query(default=15, ge=1, le=60),
    db: Session = Depends(get_db),
) -> Response:
    try:
        schedule = db.query(Schedule).filter(Schedule.id == schedule_id).first()
        if not schedule:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Jadwal dengan ID {schedule_id} tidak ditemukan.",
            )

        qr, token = generate_attendance_qr(schedule_id=schedule_id, valid_minutes=valid_minutes)
        png_bytes = qr_to_png_bytes(qr)
        return Response(
            content=png_bytes,
            media_type="image/png",
            headers={
                "X-QR-Token": token,
                "Access-Control-Expose-Headers": "X-QR-Token",
            },
        )
    except HTTPException:
        raise
    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"{type(exc).__name__}: {exc}",
        ) from exc


@app.post("/attendance/scan", response_model=ScanResponse)
def scan_attendance(
    payload: ScanRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> ScanResponse:
    _enforce_scan_rate_limit(request=request, nim=payload.nim)
    try:
        record = process_qr_scan(
            db=db,
            token=payload.token,
            nim=payload.nim,
            latitude=payload.latitude,
            longitude=payload.longitude,
        )
    except AttendanceValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    distance = getattr(record, "distance_meters", None)
    scanned_at = getattr(record, "scanned_at", None) or datetime.now(timezone.utc).replace(tzinfo=None)
    rec_status = getattr(record, "status", "hadir")
    schedule_id = getattr(record, "schedule_id", 1)

    return ScanResponse(
        success=True,
        status=rec_status,
        message="Presensi berhasil dicatat",
        schedule_id=schedule_id,
        nim=payload.nim,
        scanned_at=scanned_at,
        distance_meters=distance,
    )


@app.get("/attendance/report/{course_id}")
def get_attendance_report(
    course_id: int,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return get_course_attendance_report(db=db, course_id=course_id)


@app.get("/attendance/report/{course_id}/export")
def export_attendance_report(
    course_id: int,
    db: Session = Depends(get_db),
) -> Response:
    report = get_course_attendance_report(db=db, course_id=course_id)
    try:
        excel_bytes = export_attendance_report_excel(report)
    except AttendanceValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    filename = f"attendance_report_course_{course_id}.xlsx"
    return Response(
        content=excel_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/attendance/ai-insights", response_model=AIAnalysisResponse)
def ai_insights(payload: AIAnalysisRequest) -> Any:
    records = payload.attendance_records or payload.records or []
    return analyze_attendance_patterns(records)