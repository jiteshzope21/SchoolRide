from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field
from app.models.enums import GPSSourceType, OperationalStatus


class GPSDeviceMeta(BaseModel):
    manufacturer: Optional[str] = Field(None, max_length=100)
    model: Optional[str] = Field(None, max_length=100)
    device_identifier: Optional[str] = Field(None, max_length=100)
    protocol: Optional[str] = Field(None, max_length=50)


class VehicleCreate(BaseModel):
    registration_number: str = Field(..., min_length=2, max_length=40)
    vehicle_type: str = Field(default="BUS", min_length=2, max_length=40)
    capacity: int = Field(..., ge=1, le=120)
    manufacturer: Optional[str] = Field(None, max_length=100)
    model: Optional[str] = Field(None, max_length=100)
    gps_tracking_source: GPSSourceType = GPSSourceType.HARDWARE
    gps_device: Optional[GPSDeviceMeta] = None
    operational_status: OperationalStatus = OperationalStatus.ACTIVE


class VehicleUpdate(BaseModel):
    registration_number: Optional[str] = Field(None, min_length=2, max_length=40)
    vehicle_type: Optional[str] = Field(None, min_length=2, max_length=40)
    capacity: Optional[int] = Field(None, ge=1, le=120)
    manufacturer: Optional[str] = Field(None, max_length=100)
    model: Optional[str] = Field(None, max_length=100)
    gps_tracking_source: Optional[GPSSourceType] = None
    gps_device: Optional[GPSDeviceMeta] = None
    operational_status: Optional[OperationalStatus] = None


class AssignDriverRequest(BaseModel):
    driver_id: Optional[str] = None  # None to unassign


class VehicleOut(BaseModel):
    id: str
    school_id: str
    registration_number: str
    vehicle_type: str
    capacity: int
    manufacturer: Optional[str] = None
    model: Optional[str] = None
    assigned_driver_id: Optional[str] = None
    assigned_driver_summary: Optional[dict] = None
    gps_tracking_source: GPSSourceType
    gps_device_id: Optional[str] = None
    gps_device_summary: Optional[dict] = None
    operational_status: OperationalStatus
    allocated_student_count: int = 0
    created_at: Optional[datetime] = None
