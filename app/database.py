import os
from datetime import datetime, timedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base

DATABASE_URL = "sqlite:///./attendance.db"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def seed_initial_data(db) -> None:
    from app.models import CourseEnrollment, Schedule

    existing = db.query(Schedule).filter(Schedule.id == 1).first()
    if not existing:
        now_local = datetime.now().replace(tzinfo=None)
        start_time_val = now_local - timedelta(minutes=5)
        schedule = Schedule(
            id=1,
            course_id=1,
            course_code="SI301",
            course_name="Sistem Informasi Akademik",
            day_of_week=now_local.strftime("%A"),
            start_time=start_time_val,
            room_latitude=-6.3069,
            room_longitude=106.8295,
            max_radius_meters=150.0,
        )
        db.add(schedule)

    sample_enrollments = [
        (1, "251635001", "Mahasiswa Satu"),
        (1, "251635002", "Mahasiswa Dua"),
        (1, "251635006", "Dira Rassya Alfatih"),
    ]
    for course_id, nim, name in sample_enrollments:
        exists_enroll = (
            db.query(CourseEnrollment)
            .filter(CourseEnrollment.course_id == course_id, CourseEnrollment.nim == nim)
            .first()
        )
        if not exists_enroll:
            db.add(CourseEnrollment(course_id=course_id, nim=nim, student_name=name))

    db.commit()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db_and_seed() -> None:
    """Membuat seluruh tabel di database dan mengisi data awal (seed)."""
    import app.models  # noqa: F401

    if os.getenv("PYTEST_CURRENT_TEST"):
        Base.metadata.drop_all(bind=engine)

    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()