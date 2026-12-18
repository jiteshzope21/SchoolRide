from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, Field
from app.models.enums import AccountStatus, TransportationStatus
from app.schemas.common import LatLng


class StudentCreate(BaseModel):
    admission_number: str = Field(..., min_length=1, max_length=50)
    full_name: str = Field(..., min_length=2, max_length=150)
    class_name: str = Field(..., min_length=1, max_length=30)
    division: str = Field(..., min_length=1, max_length=20)
    date_of_birth: Optional[date] = None
    parent_ids: List[str] = Field(default_factory=list)
    residential_address: str = Field(..., min_length=3, max_length=400)
    home_location: Optional[LatLng] = None
    transportation_status: TransportationStatus = TransportationStatus.REQUIRED
    preferred_pickup_note: Optional[str] = Field(None, max_length=250)
    preferred_drop_note: Optional[str] = Field(None, max_length=250)


class StudentUpdate(BaseModel):
    admission_number: Optional[str] = Field(None, min_length=1, max_length=50)
    full_name: Optional[str] = Field(None, min_length=2, max_length=150)
    class_name: Optional[str] = Field(None, min_length=1, max_length=30)
    division: Optional[str] = Field(None, min_length=1, max_length=20)
    date_of_birth: Optional[date] = None
    parent_ids: Optional[List[str]] = None
    residential_address: Optional[str] = Field(None, min_length=3, max_length=400)
    home_location: Optional[LatLng] = None
    transportation_status: Optional[TransportationStatus] = None
    preferred_pickup_note: Optional[str] = Field(None, max_length=250)
    preferred_drop_note: Optional[str] = Field(None, max_length=250)
    account_status: Optional[AccountStatus] = None


class StudentOut(BaseModel):
    id: str
    school_id: str
    admission_number: str
    full_name: str
    class_name: str
    division: str
    date_of_birth: Optional[str] = None
    parent_ids: List[str] = Field(default_factory=list)
    residential_address: str
    home_location: Optional[LatLng] = None
    transportation_status: TransportationStatus
    preferred_pickup_note: Optional[str] = None
    preferred_drop_note: Optional[str] = None
    account_status: AccountStatus
    allocation_summary: Optional[dict] = None
    parents_summary: List[dict] = Field(default_factory=list)
    created_at: Optional[datetime] = None
