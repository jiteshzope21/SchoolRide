from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, Field
from app.models.enums import GPSSourceType


class NormalizedGPSEventIn(BaseModel):
    vehicle_id: Optional[str] = None
    trip_id: Optional[str] = None
    device_identifier: Optional[str] = None
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    speed: float = Field(default=0.0, ge=0.0, le=200.0)
    heading: Optional[float] = Field(default=None, ge=0.0, le=360.0)
    accuracy: Optional[float] = Field(default=None, ge=0.0, le=5000.0)
    recorded_at: datetime
    source_type: GPSSourceType
    metadata: Optional[dict[str, Any]] = None


class HardwareGPSPayloadIn(BaseModel):
    device_identifier: str = Field(..., min_length=3, max_length=100)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    speed: float = Field(default=0.0, ge=0.0, le=200.0)
    heading: Optional[float] = Field(default=None, ge=0.0, le=360.0)
    accuracy: Optional[float] = Field(default=None, ge=0.0, le=5000.0)
    recorded_at: datetime
    metadata: Optional[dict[str, Any]] = None


class GPSDeviceRegisterRequest(BaseModel):
    vehicle_id: str
    device_identifier: str = Field(..., min_length=3, max_length=100)
    manufacturer: Optional[str] = Field(None, max_length=100)
    model: Optional[str] = Field(None, max_length=100)
    protocol: str = Field(default="HTTPS_JSON", max_length=50)


class GPSDeviceOut(BaseModel):
    id: str
    school_id: str
    vehicle_id: str
    device_identifier: str
    manufacturer: Optional[str] = None
    model: Optional[str] = None
    protocol: str
    status: str
    last_heartbeat_at: Optional[datetime] = None
    api_key_plaintext: Optional[str] = None  # Returned ONLY on registration/key rotation


class LiveVehicleLocationOut(BaseModel):
    vehicle_id: str
    school_id: str
    trip_id: Optional[str] = None
    driver_id: Optional[str] = None
    latitude: float
    longitude: float
    speed: float
    heading: Optional[float] = None
    accuracy: Optional[float] = None
    source_type: GPSSourceType
    device_identifier: Optional[str] = None
    recorded_at: datetime
    received_at: datetime
    is_stale: bool = False
    is_simulated: bool = False
