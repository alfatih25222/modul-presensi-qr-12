from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import relationship
from app.database import Base


class Schedule(Base):
    __tablename__ = "schedules"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, nullable=False, index=True)
    course_code = Column(String(32), nullable=False)
    course_name = Column(String(120), nullable=False)
    day_of_week = Column(String(20), nullable=False)
    start_time = Column(DateTime, nullable=False)

    # Opsional: koordinat ruangan & radius toleransi (meter)
    room_latitude = Column(Float, nullable=True)
    room_longitude = Column(Float, nullable=True)
    max_radius_meters = Column(Float, nullable=False, default=150.0)

    attendances = relationship("AttendanceRecord", back_populates="schedule")


class CourseEnrollment(Base):
    __tablename__ = "course_enrollments"
    __table_args__ = (
        UniqueConstraint("course_id", "nim", name="uq_course_nim"),
    )

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, nullable=False, index=True)
    nim = Column(String(32), nullable=False, index=True)
    student_name = Column(String(120), nullable=True)


class AttendanceRecord(Base):
    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint("schedule_id", "nim", name="uq_schedule_nim"),
    )

    id = Column(Integer, primary_key=True, index=True)
    schedule_id = Column(Integer, ForeignKey("schedules.id"), nullable=False, index=True)
    nim = Column(String(32), nullable=False, index=True)
    status = Column(String(20), nullable=False)  # "hadir" atau "terlambat"
    scanned_at = Column(DateTime, nullable=False)

    # Opsional: koordinat scan & jarak terhitung (meter)
    scan_latitude = Column(Float, nullable=True)
    scan_longitude = Column(Float, nullable=True)
    distance_meters = Column(Float, nullable=True)

    schedule = relationship("Schedule", back_populates="attendances")