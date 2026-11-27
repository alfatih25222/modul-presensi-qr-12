import io
import pandas as pd
from sqlalchemy.orm import Session
from app import models


def build_course_attendance_report(db: Session, course_id: int, total_sessions: int = 16) -> dict:
    course = db.query(models.Course).filter(models.Course.id == course_id).first()
    if not course:
        return {"error": f"Mata kuliah dengan ID {course_id} tidak ditemukan."}

    enrollments = (
        db.query(models.Enrollment)
        .filter(models.Enrollment.course_id == course_id)
        .all()
    )
    schedule_ids = [s.id for s in course.schedules]

    rows = []
    warnings = []

    for enr in enrollments:
        student = enr.student
        records = (
            db.query(models.AttendanceRecord)
            .filter(
                models.AttendanceRecord.student_id == student.id,
                models.AttendanceRecord.schedule_id.in_(schedule_ids) if schedule_ids else False,
            )
            .all()
        )

        hadir_count = sum(1 for r in records if r.status in ("hadir", "terlambat"))
        tepat_waktu = sum(1 for r in records if r.status == "hadir")
        terlambat_count = sum(1 for r in records if r.status == "terlambat")

        effective_sessions = max(total_sessions, len(records), 1)
        percentage = round((hadir_count / effective_sessions) * 100.0, 2)
        is_warning = percentage < 75.0

        row = {
            "nim": student.nim,
            "name": student.name,
            "hadir_tepat_waktu": tepat_waktu,
            "terlambat": terlambat_count,
            "total_kehadiran": hadir_count,
            "total_pertemuan": effective_sessions,
            "persentase_kehadiran": percentage,
            "warning": is_warning,
        }
        rows.append(row)
        if is_warning:
            warnings.append(row)

    return {
        "course_id": course.id,
        "course_code": course.code,
        "course_name": course.name,
        "threshold_percentage": 75.0,
        "students": rows,
        "warning_students": warnings,
    }


def export_course_report_to_excel(db: Session, course_id: int, total_sessions: int = 16) -> bytes:
    report = build_course_attendance_report(db, course_id=course_id, total_sessions=total_sessions)
    if "error" in report:
        raise ValueError(report["error"])

    df_all = pd.DataFrame(report["students"])
    df_warn = pd.DataFrame(report["warning_students"])

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        if df_all.empty:
            pd.DataFrame(columns=["nim", "name", "total_kehadiran", "persentase_kehadiran", "warning"]).to_excel(
                writer, sheet_name="Rekap Presensi", index=False
            )
        else:
            df_all.to_excel(writer, sheet_name="Rekap Presensi", index=False)

        if df_warn.empty:
            pd.DataFrame(columns=["nim", "name", "persentase_kehadiran", "warning"]).to_excel(
                writer, sheet_name="Warning <75%", index=False
            )
        else:
            df_warn.to_excel(writer, sheet_name="Warning <75%", index=False)

    output.seek(0)
    return output.getvalue()
