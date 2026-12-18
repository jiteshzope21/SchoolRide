from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field
from app.models.enums import TripType


class RecurringScheduleCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    trip_type: TripType
    vehicle_id: str
    driver_id: str
    route_id: str
    days_of_week: List[Literal["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]] = Field(
        default_factory=lambda: ["MON", "TUE", "WED", "THU", "FRI"]
    )
    scheduled_start_time: str = Field(..., pattern=r"^\d{2}:\d{2}$")
    expected_completion_time: Optional[str] = Field(None, pattern=r"^\d{2}:\d{2}$")
    effective_from: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    effective_until: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    auto_mark_ready: bool = True


class RecurringScheduleOut(BaseModel):
    id: str
    school_id: str
    name: str
    trip_type: TripType
    vehicle_id: str
    vehicle_registration: Optional[str] = None
    driver_id: str
    driver_name: Optional[str] = None
    route_id: str
    route_name: Optional[str] = None
    days_of_week: List[str]
    scheduled_start_time: str
    expected_completion_time: Optional[str] = None
    effective_from: str
    effective_until: Optional[str] = None
    auto_mark_ready: bool
    active: bool
    created_at: datetime


class GenerateTripsRequest(BaseModel):
    start_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    days_ahead: int = Field(default=1, ge=1, le=30)


class PreTripChecklistRequest(BaseModel):
    brakes_ok: bool = True
    lights_ok: bool = True
    tires_ok: bool = True
    first_aid_kit_ok: bool = True
    fire_extinguisher_ok: bool = True
    gps_device_ok: bool = True
    notes: Optional[str] = Field(None, max_length=300)


class VehicleDocumentCreate(BaseModel):
    doc_type: Literal["REGISTRATION", "INSURANCE", "FITNESS", "PERMIT", "PUC", "OTHER"]
    document_number: str = Field(..., min_length=2, max_length=80)
    expiry_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    notes: Optional[str] = Field(None, max_length=250)


class VehicleDocumentOut(BaseModel):
    id: str
    school_id: str
    vehicle_id: str
    vehicle_registration: Optional[str] = None
    doc_type: str
    document_number: str
    expiry_date: str
    days_remaining: int
    status: Literal["VALID", "EXPIRING_SOON", "EXPIRED"]
    notes: Optional[str] = None
    created_at: datetime
