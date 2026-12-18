from datetime import date, datetime
from typing import Any, List, Optional
from pydantic import BaseModel, Field
from app.models.enums import RouteDeviationStatus, TripStatus, TripType


class TripCreate(BaseModel):
    vehicle_id: str
    driver_id: str
    route_id: str
    trip_type: TripType
    scheduled_date: date
    scheduled_start_time: str = Field(..., min_length=4, max_length=10, description="HH:MM (24h)")
    expected_completion_time: Optional[str] = Field(None, max_length=10)
    mark_ready: bool = True


class TripCancelRequest(BaseModel):
    reason: Optional[str] = Field(None, max_length=300)


class TripOut(BaseModel):
    id: str
    school_id: str
    vehicle_id: str
    vehicle_summary: Optional[dict] = None
    driver_id: str
    driver_summary: Optional[dict] = None
    route_id: str
    route_summary: Optional[dict] = None
    trip_type: TripType
    scheduled_date: str
    scheduled_start_time: str
    expected_completion_time: Optional[str] = None
    actual_start_time: Optional[datetime] = None
    actual_completion_time: Optional[datetime] = None
    status: TripStatus
    deviation_status: RouteDeviationStatus = RouteDeviationStatus.NORMAL
    arrived_stop_ids: List[str] = Field(default_factory=list)
    completed_stop_ids: List[str] = Field(default_factory=list)
    current_stop_id: Optional[str] = None
    upcoming_stop_id: Optional[str] = None
    attendance_summary: Optional[dict] = None
    created_at: Optional[datetime] = None


class TripEventOut(BaseModel):
    id: str
    school_id: str
    trip_id: str
    event_type: str
    actor_id: Optional[str] = None
    actor_role: Optional[str] = None
    timestamp: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)
