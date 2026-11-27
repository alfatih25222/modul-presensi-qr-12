import io
from datetime import datetime, timedelta, timezone
import jwt
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.testclient import TestClient

from app.database import Base, get_db
from app.main import app
from app.models import CourseEnrollment, Schedule
from app.qr_service import ALGORITHM, SECRET_KEY

SQLALCHEMY_DATABASE_URL = "sqlite:///./test_geo.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    try:
        now_local = datetime.now().replace(tzinfo=None)
        sched = Schedule(
            id=1,
            course_id=1,
            course_code="SI301",
            course_name="Sistem Informasi Akademik",
            day_of_week=now_local.strftime("%A"),
            start_time=now_local - timedelta(minutes=5),
            room_latitude=-6.3069,
            room_longitude=106.8295,
            max_radius_meters=150.0,
        )
        db.add(sched)
        db.add_all([
            CourseEnrollment(course_id=1, nim="251635001", student_name="Mahasiswa Satu"),
            CourseEnrollment(course_id=1, nim="251635002", student_name="Mahasiswa Dua"),
            CourseEnrollment(course_id=1, nim="251635006", student_name="Dira Rassya Alfatih"),
        ])
        db.commit()
    finally:
        db.close()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def test_scan_within_radius_succeeds(client: TestClient):
    qr_res = client.get("/attendance/qr/1")
    assert qr_res.status_code == 200
    assert qr_res.headers["content-type"] == "image/png"
    token = qr_res.headers.get("x-qr-token")
    assert token

    res = client.post(
        "/attendance/scan",
        json={
            "token": token,
            "nim": "251635001",
            "latitude": -6.3071,
            "longitude": 106.8297,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["status"] == "hadir"
    assert data["distance_meters"] is not None
    assert data["distance_meters"] <= 150.0


def test_scan_outside_radius_rejected(client: TestClient):
    qr_res = client.get("/attendance/qr/1")
    assert qr_res.status_code == 200
    token = qr_res.headers.get("x-qr-token")
    assert token

    res = client.post(
        "/attendance/scan",
        json={
            "token": token,
            "nim": "251635002",
            "latitude": -6.1754,
            "longitude": 106.8272,
        },
    )
    assert res.status_code == 403


def test_duplicate_scan_rejected(client: TestClient):
    qr_res = client.get("/attendance/qr/1")
    token = qr_res.headers.get("x-qr-token")

    first = client.post(
        "/attendance/scan",
        json={"token": token, "nim": "251635001"},
    )
    assert first.status_code == 200

    second = client.post(
        "/attendance/scan",
        json={"token": token, "nim": "251635001"},
    )
    assert second.status_code == 409


def test_unenrolled_student_rejected(client: TestClient):
    qr_res = client.get("/attendance/qr/1")
    token = qr_res.headers.get("x-qr-token")

    res = client.post(
        "/attendance/scan",
        json={"token": token, "nim": "999999999"},
    )
    assert res.status_code == 403


def test_expired_qr_token_rejected(client: TestClient):
    expired_payload = {
        "schedule_id": 1,
        "iat": datetime.now(timezone.utc) - timedelta(minutes=30),
        "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
    }
    expired_token = jwt.encode(expired_payload, SECRET_KEY, algorithm=ALGORITHM)

    res = client.post(
        "/attendance/scan",
        json={"token": expired_token, "nim": "251635001"},
    )
    assert res.status_code == 401


def test_report_and_excel_export(client: TestClient):
    qr_res = client.get("/attendance/qr/1")
    token = qr_res.headers.get("x-qr-token")

    scan_res = client.post(
        "/attendance/scan",
        json={"token": token, "nim": "251635001"},
    )
    assert scan_res.status_code == 200

    report_res = client.get("/attendance/report/1")
    assert report_res.status_code == 200
    report = report_res.json()
    assert report["course_id"] == 1
    assert len(report["low_attendance_warnings"]) >= 1

    excel_res = client.get("/attendance/report/1/export")
    assert excel_res.status_code == 200
    assert (
        excel_res.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert len(excel_res.content) > 100
    assert io.BytesIO(excel_res.content).getvalue()[:2] == b"PK"


def test_ai_attendance_insights(client: TestClient):
    payload = {
        "attendance_records": [
            {"nim": "251635001", "name": "Mahasiswa A", "status": "alpha", "day_of_week": "Monday", "time_slot": "07:00"},
            {"nim": "251635001", "name": "Mahasiswa A", "status": "alpha", "day_of_week": "Monday", "time_slot": "07:00"},
            {"nim": "251635001", "name": "Mahasiswa A", "status": "alpha", "day_of_week": "Monday", "time_slot": "07:00"},
            {"nim": "251635001", "name": "Mahasiswa A", "status": "hadir", "day_of_week": "Wednesday", "time_slot": "10:00"},
            {"nim": "251635002", "name": "Mahasiswa B", "status": "alpha", "day_of_week": "Monday", "time_slot": "07:00"},
            {"nim": "251635002", "name": "Mahasiswa B", "status": "hadir", "day_of_week": "Monday", "time_slot": "07:00"},
        ]
    }
    res = client.post("/attendance/ai-insights", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["summary"]
    assert len(data["insights"]) > 0
    assert len(data["anomalies"]) > 0
    assert len(data["recommendations"]) > 0