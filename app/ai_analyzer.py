from collections import defaultdict
from typing import Any, Dict, List


def _normalize_record(rec: Any) -> Dict[str, Any]:
    if isinstance(rec, dict):
        return rec
    return {
        "nim": getattr(rec, "nim", None),
        "name": getattr(rec, "name", None),
        "course_id": getattr(rec, "course_id", None),
        "schedule_id": getattr(rec, "schedule_id", None),
        "status": str(getattr(rec, "status", "")).lower(),
        "day_of_week": getattr(rec, "day_of_week", None),
        "time_slot": getattr(rec, "time_slot", None),
        "recorded_at": getattr(rec, "recorded_at", None),
    }


def analyze_attendance_patterns(records: List[Any]) -> Dict[str, Any]:
    """
    Menganalisis data presensi:
    1. Persentase kehadiran per mahasiswa
    2. Identifikasi mahasiswa dengan presensi < 75% (warning)
    3. Deteksi pola hari/jam dengan absent rate tinggi
    4. Rekomendasi tindakan terstruktur dalam JSON
    """
    norm_records = [_normalize_record(r) for r in (records or [])]
    if not norm_records:
        return {
            "summary": "Belum ada data presensi untuk dianalisis.",
            "insights": [],
            "anomalies": [],
            "recommendations": [],
        }

    student_counts: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"name": None, "total": 0, "attended": 0, "absent": 0, "absent_days": defaultdict(int)}
    )
    slot_counts: Dict[str, Dict[str, int]] = defaultdict(lambda: {"total": 0, "absent": 0})

    attended_statuses = {"hadir", "terlambat", "present", "late"}
    absent_statuses = {"alpha", "absen", "absent", "tidak hadir"}

    for rec in norm_records:
        nim = str(rec.get("nim") or "unknown")
        name = rec.get("name") or nim
        status = str(rec.get("status") or "").strip().lower()

        day = rec.get("day_of_week")
        time_slot = rec.get("time_slot")
        recorded_at = rec.get("recorded_at")
        if recorded_at is not None and hasattr(recorded_at, "strftime"):
            if not day:
                day = recorded_at.strftime("%A")
            if not time_slot:
                time_slot = recorded_at.strftime("%H:%M")

        st = student_counts[nim]
        st["name"] = name
        st["total"] += 1

        is_attended = status in attended_statuses
        is_absent = status in absent_statuses or not is_attended

        if is_attended:
            st["attended"] += 1
        elif is_absent:
            st["absent"] += 1
            if day:
                st["absent_days"][str(day)] += 1

        slot_key_parts = [str(p) for p in (day, time_slot) if p]
        if slot_key_parts:
            slot_label = " ".join(slot_key_parts)
            slot_counts[slot_label]["total"] += 1
            if not is_attended:
                slot_counts[slot_label]["absent"] += 1

    insights: List[Dict[str, Any]] = []
    anomalies: List[Dict[str, Any]] = []
    recommendations: List[Dict[str, Any]] = []

    low_attendance_students: List[Dict[str, Any]] = []
    for nim, st in student_counts.items():
        total = max(st["total"], 1)
        pct = round((st["attended"] / total) * 100.0, 2)
        student_insight = {
            "nim": nim,
            "name": st["name"],
            "attended": st["attended"],
            "absent": st["absent"],
            "total_sessions": st["total"],
            "attendance_percentage": pct,
            "warning": pct < 75.0,
        }
        insights.append(student_insight)

        if pct < 75.0:
            low_attendance_students.append(student_insight)
            anomalies.append({
                "type": "low_attendance",
                "nim": nim,
                "name": st["name"],
                "attendance_percentage": pct,
                "message": f"Mahasiswa {st['name']} ({nim}) memiliki kehadiran {pct}% (< 75%).",
            })
            recommendations.append({
                "target": nim,
                "action": f"Mahasiswa {st['name']} ({nim}) berisiko tidak memenuhi syarat presensi ({pct}%) -> hubungi untuk konseling atau pembinaan akademik.",
            })

        if st["absent_days"]:
            top_day, top_abs = max(st["absent_days"].items(), key=lambda x: x[1])
            if top_abs >= 2:
                insights.append({
                    "type": "student_day_pattern",
                    "nim": nim,
                    "name": st["name"],
                    "day_of_week": top_day,
                    "absent_count": top_abs,
                    "message": f"Mahasiswa {st['name']} ({nim}) sering absent pada hari {top_day} ({top_abs}x).",
                })
                recommendations.append({
                    "target": nim,
                    "action": f"Mahasiswa {st['name']} ({nim}) sering absent {top_day} -> hubungi untuk konseling.",
                })

    for slot_label, sc in slot_counts.items():
        if sc["total"] >= 2:
            absent_rate = round((sc["absent"] / sc["total"]) * 100.0, 2)
            if absent_rate >= 35.0:
                anomalies.append({
                    "type": "high_absent_slot",
                    "slot": slot_label,
                    "absent_rate": absent_rate,
                    "message": f"Jadwal/sesi {slot_label} memiliki absent rate {absent_rate}%.",
                })
                recommendations.append({
                    "target": slot_label,
                    "action": f"Jadwal {slot_label} memiliki absent rate {absent_rate}% -> pertimbangkan reschedule atau evaluasi jam kuliah.",
                })

    summary = (
        f"Menganalisis {len(norm_records)} record presensi untuk {len(student_counts)} mahasiswa; "
        f"{len(low_attendance_students)} mahasiswa berada di bawah ambang 75%."
    )

    return {
        "summary": summary,
        "insights": insights,
        "anomalies": anomalies,
        "recommendations": recommendations,
    }