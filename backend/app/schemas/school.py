from typing import List, Optional
from pydantic import BaseModel, Field
from app.models.enums import GPSSourceType
from app.schemas.common import LatLng


class SchoolConfig(BaseModel):
    working_days: List[str] = Field(
        default_factory=lambda: ["MON", "TUE", "WED", "THU", "FRI"]
    )
    timezone: str = "UTC"
    auto_trip_generation_enabled: bool = True
    morning_intention_cutoff_hhmm: Optional[str] = None
    afternoon_intention_cutoff_hhmm: Optional[str] = None
    default_geofence_radius_meters: int = Field(default=150, ge=30, le=1000)
    default_gps_source: GPSSourceType = GPSSourceType.HARDWARE
    allow_driver_multiple_vehicles: bool = False
    expose_driver_contact_to_parents: bool = True


class SchoolOut(BaseModel):
    id: str
    name: str
    address: str
    contact_number: str
    transport_contact: str
    location: LatLng
    academic_year: str
    configuration: SchoolConfig


class SchoolUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=200)
    address: Optional[str] = Field(None, min_length=3, max_length=400)
    contact_number: Optional[str] = Field(None, min_length=5, max_length=30)
    transport_contact: Optional[str] = Field(None, min_length=5, max_length=30)
    location: Optional[LatLng] = None
    academic_year: Optional[str] = Field(None, min_length=4, max_length=30)
    configuration: Optional[SchoolConfig] = None


class DashboardStatsOut(BaseModel):
    total_students: int
    total_parents: int
    total_drivers: int
    total_vehicles: int
    active_vehicles: int
    available_vehicles: int
    total_routes: int
    students_allocated: int
    students_unallocated: int
    drivers_unassigned: int
    vehicles_unassigned: int
