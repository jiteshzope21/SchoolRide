from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, EmailStr, Field
from app.models.enums import AccountStatus, DriverAvailabilityStatus


class DriverCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    mobile_number: str = Field(..., min_length=7, max_length=20)
    email: Optional[EmailStr] = None
    emergency_contact: str = Field(..., min_length=7, max_length=20)
    license_number: str = Field(..., min_length=3, max_length=60)
    license_expiry: date
    address: Optional[str] = Field(None, max_length=300)
    initial_password: str = Field(..., min_length=8, max_length=128)


class DriverUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=150)
    mobile_number: Optional[str] = Field(None, min_length=7, max_length=20)
    email: Optional[EmailStr] = None
    emergency_contact: Optional[str] = Field(None, min_length=7, max_length=20)
    license_number: Optional[str] = Field(None, min_length=3, max_length=60)
    license_expiry: Optional[date] = None
    address: Optional[str] = Field(None, max_length=300)
    availability_status: Optional[DriverAvailabilityStatus] = None
    account_status: Optional[AccountStatus] = None


class AssignVehicleRequest(BaseModel):
    vehicle_id: Optional[str] = None  # None to unassign


class DriverOut(BaseModel):
    id: str
    user_id: str
    school_id: str
    full_name: str
    mobile_number: str
    email: Optional[str] = None
    emergency_contact: str
    license_number: str
    license_expiry: str
    address: Optional[str] = None
    assigned_vehicle_id: Optional[str] = None
    assigned_vehicle_summary: Optional[dict] = None
    availability_status: DriverAvailabilityStatus
    account_status: AccountStatus
    must_change_password: bool = False
    created_at: Optional[datetime] = None
