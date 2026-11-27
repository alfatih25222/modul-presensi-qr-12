from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ScanAttendanceRequest(BaseModel):
    token: str = Field(..., min_length=10)
    nim: str = Field(..., min_length=3, max_length=32)
    latitude: Optional[float] = Field(default=None, ge=-90.0, le=90.0)
    longitude: Optional[float] = Field(default=None, ge=-180.0, le=180.0)


class ScanAttendanceResponse(BaseModel):
    success: bool
    status: str
    message: str
    schedule_id: int
    nim: str
    scanned_at: datetime
    distance_meters: Optional[float] = None


ScanRequest = ScanAttendanceRequest
ScanResponse = ScanAttendanceResponse


class AttendanceInputRecord(BaseModel):
    nim: str
    name: Optional[str] = None
    course_id: Optional[int] = None
    schedule_id: Optional[int] = None
    status: str
    day_of_week: Optional[str] = None
    time_slot: Optional[str] = None
    recorded_at: Optional[datetime] = None


class AIInsightsRequest(BaseModel):
    attendance_records: List[AttendanceInputRecord]


class AIAnalysisRequest(BaseModel):
    attendance_records: Optional[List[AttendanceInputRecord]] = None
    records: Optional[List[Dict[str, Any]]] = None
    schedule_id: Optional[int] = None
    course_id: Optional[int] = None


class AIAnalysisResponse(BaseModel):
    summary: Optional[str] = None
    insights: List[Any] = Field(default_factory=list)
    anomalies: List[Any] = Field(default_factory=list)
    recommendations: List[Any] = Field(default_factory=list)