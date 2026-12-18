from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, EmailStr, Field
from app.models.enums import AccountStatus, TransportationStatus
from app.schemas.common import LatLng
from app.schemas.parent import ParentOut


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


class UnifiedStudentRegistrationRequest(BaseModel):
    # Student info
    admission_number: str = Field(..., min_length=1, max_length=50)
    full_name: str = Field(..., min_length=2, max_length=150)
    class_name: str = Field(..., min_length=1, max_length=30)
    division: str = Field(..., min_length=1, max_length=20)
    date_of_birth: Optional[date] = None
    gender: Optional[str] = Field(None, max_length=20)
    residential_address: str = Field(..., min_length=3, max_length=400)
    home_location: Optional[LatLng] = None
    transportation_status: TransportationStatus = TransportationStatus.REQUIRED
    preferred_pickup_note: Optional[str] = Field(None, max_length=250)
    preferred_drop_note: Optional[str] = Field(None, max_length=250)

    # Parent / Guardian info
    parent_full_name: str = Field(..., min_length=2, max_length=150)
    parent_mobile_number: str = Field(..., min_length=7, max_length=20)
    parent_email: Optional[EmailStr] = None
    parent_relationship: str = Field(default="Parent", max_length=60)
    secondary_guardian_contact: Optional[str] = Field(None, max_length=30)
    emergency_contact: Optional[str] = Field(None, max_length=30)
    confirm_name_mismatch: bool = False

    # Optional Transport Allocation
    auto_allocate: bool = False
    vehicle_id: Optional[str] = None
    morning_route_id: Optional[str] = None
    morning_stop_id: Optional[str] = None
    afternoon_route_id: Optional[str] = None
    afternoon_stop_id: Optional[str] = None


class UnifiedStudentRegistrationResponse(BaseModel):
    student: StudentOut
    parent: ParentOut
    parent_action: str
    activation_token: Optional[str] = None
    activation_url: Optional[str] = None
    allocation_created: bool = False
    allocation_warnings: List[str] = Field(default_factory=list)


class BulkImportRowPreview(BaseModel):
    row_number: int
    admission_number: str = ""
    full_name: str = ""
    class_name: str = ""
    division: str = ""
    residential_address: str = ""
    transportation_status: str = "REQUIRED"
    parent_full_name: str = ""
    parent_mobile_number: str = ""
    parent_email: Optional[str] = None
    parent_relationship: str = "Parent"
    valid: bool = False
    parent_match_status: str = "NEW"  # NEW | REUSE_EXISTING | NAME_CONFLICT
    errors: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class BulkImportPreviewResponse(BaseModel):
    total_rows: int
    valid_count: int
    invalid_count: int
    rows: List[BulkImportRowPreview]


class BulkImportConfirmRequest(BaseModel):
    rows: List[UnifiedStudentRegistrationRequest]


class BulkImportRowResult(BaseModel):
    row_number: int
    admission_number: str
    status: str  # IMPORTED | FAILED
    parent_action: Optional[str] = None
    activation_url: Optional[str] = None
    error: Optional[str] = None


class BulkImportConfirmResponse(BaseModel):
    imported_count: int
    failed_count: int
    new_parents_created: int
    existing_parents_reused: int
    results: List[BulkImportRowResult]
