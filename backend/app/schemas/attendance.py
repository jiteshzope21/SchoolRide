from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field
from app.models.enums import AttendanceStatus


class AttendanceActionRequest(BaseModel):
    trip_id: str
    student_id: str
    stop_id: Optional[str] = None
    note: Optional[str] = Field(None, max_length=250)
    idempotency_key: Optional[str] = Field(None, max_length=100)


class AttendanceCorrectionRequest(BaseModel):
    status: AttendanceStatus
    note: str = Field(..., min_length=3, max_length=300)


class TripAttendanceOut(BaseModel):
    id: str
    school_id: str
    trip_id: str
    student_id: str
    student_name: str
    admission_number: Optional[str] = None
    class_name: Optional[str] = None
    division: Optional[str] = None
    stop_id: Optional[str] = None
    stop_name: Optional[str] = None
    stop_address: Optional[str] = None
    status: AttendanceStatus
    boarded_at: Optional[datetime] = None
    dropped_off_at: Optional[datetime] = None
    marked_at: Optional[datetime] = None
    note: Optional[str] = None
