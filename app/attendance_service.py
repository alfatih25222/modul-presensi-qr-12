import io
import math
from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import status
from sqlalchemy.orm import Session

from app import qr_service
from app.models import AttendanceRecord, CourseEnrollment, Schedule


class AttendanceValidationError(Exception):
    """Error validasi presensi QR (token tidak valid/kedaluwarsa, duplikat, di luar radius, dll)."""

    def __init__(self, message: str, status_code: int = status.HTTP_400_BAD_REQUEST):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Menghitung jarak antara dua titik koordinat (dalam meter)."""
    earth_radius_m = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(earth_radius_m * c, 2)


def validate_geolocation(
    schedule: Schedule,
    latitude: Optional[float],
    longitude: Optional[float],
) -> Optional[float]:
    """
    Validasi geolokasi opsional:
- Jika jadwal memiliki koordinat ruangan dan user mengirim lat & lon, cek radius.
- Jika hanya salah satu koordinat dikirim, tolak.
- Jika koordinat tidak dikirim, kembalikan None (tetap kompatibel dengan scan tanpa lokasi).
    """
    if (latitude is None) ^ (longitude is None):
        raise AttendanceValidationError(
            "Latitude dan longitude harus dikirim bersamaan.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if latitude is None or longitude is None:
        return None

    if schedule.room_latitude is None or schedule.room_longitude is None:
        return None

    distance = haversine_meters(
        latitude,
        longitude,
        schedule.room_latitude,
        schedule.room_longitude,
    )
    max_radius = schedule.max_radius_meters or 150.0

    if distance > max_radius:
        raise AttendanceValidationError(
            f"Lokasi scan di luar radius kelas ({distance} m > {max_radius} m). "
            "Silakan scan presensi di area ruang kuliah.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    return distance


def validate_enrollment(db: Session, schedule: Schedule, nim: str) -> None:
    """Memastikan mahasiswa terdaftar pada mata kuliah jadwal tersebut jika data enrollment tersedia."""
    course_enrollments = (
        db.query(CourseEnrollment)
        .filter(CourseEnrollment.course_id == schedule.course_id)
        .all()
    )
    if not course_enrollments:
        return

    enrolled = (
        db.query(CourseEnrollment)
        .filter(
            CourseEnrollment.course_id == schedule.course_id,
            CourseEnrollment.nim == nim,
        )
        .first()
    )
    if not enrolled:
        raise AttendanceValidationError(
            f"NIM {nim} tidak terdaftar pada mata kuliah {schedule.course_code} ({schedule.course_name}).",
            status_code=status.HTTP_403_FORBIDDEN,
        )


def record_scan_attendance(
    db: Session,
    schedule: Schedule,
    nim: str,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
    now: Optional[datetime] = None,
) -> AttendanceRecord:
    current_time = now or datetime.now().replace(tzinfo=None)
    validate_enrollment(db, schedule, nim)
    distance = validate_geolocation(schedule, latitude, longitude)

    existing = (
        db.query(AttendanceRecord)
        .filter(AttendanceRecord.schedule_id == schedule.id, AttendanceRecord.nim == nim)
        .first()
    )
    if existing:
        raise AttendanceValidationError(
            f"NIM {nim} sudah melakukan presensi pada jadwal ini.",
            status_code=status.HTTP_409_CONFLICT,
        )

    elapsed_minutes = (current_time - schedule.start_time).total_seconds() / 60.0
    if elapsed_minutes < -15:
        raise AttendanceValidationError(
            "Sesi presensi belum dibuka.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if elapsed_minutes > 30:
        raise AttendanceValidationError(
            "Waktu toleransi presensi (30 menit) telah berakhir.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    attendance_status = "hadir" if elapsed_minutes <= 15 else "terlambat"

    record = AttendanceRecord(
        schedule_id=schedule.id,
        nim=nim,
        status=attendance_status,
        scanned_at=current_time,
        scan_latitude=latitude,
        scan_longitude=longitude,
        distance_meters=distance,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def _extract_schedule_id_from_token(token: str) -> int:
    for fn_name in (
        "decode_attendance_token",
        "decode_qr_token",
        "verify_qr_token",
        "decode_token",
    ):
        fn = getattr(qr_service, fn_name, None)
        if callable(fn):
            payload = fn(token)
            if isinstance(payload, dict):
                for key in ("schedule_id", "id", "sub"):
                    if key in payload and payload[key] is not None:
                        return int(payload[key])
            elif isinstance(payload, (int, str)):
                return int(payload)

    raise AttendanceValidationError(
        "Token QR tidak valid atau kedaluwarsa.",
        status_code=status.HTTP_401_UNAUTHORIZED,
    )


def process_qr_scan(
    db: Session,
    token: str,
    nim: str,
    latitude: Optional[float] = None,
    longitude: Optional[float] = None,
) -> AttendanceRecord:
    """Memvalidasi token QR, mencari jadwal, mengecek geolokasi, dan menyimpan presensi."""
    try:
        schedule_id = _extract_schedule_id_from_token(token)
    except AttendanceValidationError:
        raise
    except Exception as exc:
        raise AttendanceValidationError(
            "Token QR tidak valid atau sudah kedaluwarsa.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc

    schedule = db.query(Schedule).filter(Schedule.id == schedule_id).first()
    if not schedule:
        raise AttendanceValidationError(
            f"Jadwal dengan ID {schedule_id} tidak ditemukan.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    return record_scan_attendance(
        db=db,
        schedule=schedule,
        nim=nim,
        latitude=latitude,
        longitude=longitude,
    )


def get_course_attendance_report(db: Session, course_id: int) -> Dict[str, Any]:
    """Menghitung persentase kehadiran per mahasiswa per MK dan daftar mahasiswa < 75%."""
    schedules = db.query(Schedule).filter(Schedule.course_id == course_id).all()
    schedule_ids = [s.id for s in schedules]
    total_sessions = len(schedules)

    enrollments = (
        db.query(CourseEnrollment)
        .filter(CourseEnrollment.course_id == course_id)
        .all()
    )
    records = (
        db.query(AttendanceRecord)
        .filter(AttendanceRecord.schedule_id.in_(schedule_ids))
        .all()
        if schedule_ids
        else []
    )

    nim_to_name: Dict[str, str] = {}
    for enr in enrollments:
        nim_to_name[enr.nim] = enr.student_name or enr.nim
    for rec in records:
        nim_to_name.setdefault(rec.nim, rec.nim)

    student_stats: Dict[str, Dict[str, int]] = {
        nim: {"hadir": 0, "terlambat": 0, "total_attended": 0}
        for nim in nim_to_name
    }

    for rec in records:
        stats = student_stats.setdefault(rec.nim, {"hadir": 0, "terlambat": 0, "total_attended": 0})
        if rec.status == "hadir":
            stats["hadir"] += 1
            stats["total_attended"] += 1
        elif rec.status == "terlambat":
            stats["terlambat"] += 1
            stats["total_attended"] += 1

    denominator = max(total_sessions, 1) if total_sessions > 0 else 1
    students_report: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    for nim, name in sorted(nim_to_name.items()):
        st = student_stats[nim]
        if total_sessions == 0:
            percentage = 0.0
        else:
            percentage = round((st["total_attended"] / denominator) * 100.0, 2)

        is_warning = percentage < 75.0
        item = {
            "nim": nim,
            "name": name,
            "hadir": st["hadir"],
            "terlambat": st["terlambat"],
            "total_attended": st["total_attended"],
            "total_sessions": total_sessions,
            "attendance_percentage": percentage,
            "warning": is_warning,
        }
        students_report.append(item)
        if is_warning:
            warnings.append(item)

    course_code = schedules[0].course_code if schedules else f"MK-{course_id}"
    course_name = schedules[0].course_name if schedules else f"Mata Kuliah {course_id}"

    return {
        "course_id": course_id,
        "course_code": course_code,
        "course_name": course_name,
        "total_sessions": total_sessions,
        "students": students_report,
        "low_attendance_warnings": warnings,
    }


def export_attendance_report_excel(report: Dict[str, Any]) -> bytes:
    """Mengekspor laporan presensi ke format Excel (.xlsx)."""
    try:
        from openpyxl import Workbook
    except ImportError as exc:
        raise AttendanceValidationError(
            "Library openpyxl belum terpasang untuk export Excel.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc

    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance Report"

    ws.append([
        "NIM",
        "Nama Mahasiswa",
        "Hadir",
        "Terlambat",
        "Total Hadir+Terlambat",
        "Total Sesi",
        "Persentase (%)",
        "Warning (<75%)",
    ])

    for st in report.get("students", []):
        ws.append([
            st["nim"],
            st["name"],
            st["hadir"],
            st["terlambat"],
            st["total_attended"],
            st["total_sessions"],
            st["attendance_percentage"],
            "YA" if st["warning"] else "TIDAK",
        ])

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()