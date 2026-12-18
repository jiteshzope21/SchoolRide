from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, Field

IntentionChoice = Literal["BOTH", "NONE", "MORNING_ONLY", "AFTERNOON_ONLY"]

ParentRequestType = Literal[
    "TEMP_PICKUP_CHANGE",
    "TEMP_DROP_CHANGE",
    "TRANSPORT_REQUIREMENT_CHANGE",
    "CONTACT_CORRECTION",
    "FEEDBACK_SUPPORT",
    "DELAY_ISSUE",
    "ATTENDANCE_DISPUTE",
]

ParentRequestStatus = Literal[
    "SUBMITTED",
    "UNDER_REVIEW",
    "APPROVED",
    "REJECTED",
    "COMPLETED",
    "CANCELLED",
]


class TransportIntentionUpsert(BaseModel):
    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    intention: IntentionChoice
    reason: Optional[str] = Field(None, max_length=250)


class TransportIntentionOut(BaseModel):
    id: str
    school_id: str
    student_id: str
    date: str
    intention: IntentionChoice
    reason: Optional[str] = None
    submitted_by_role: str
    submitted_at: datetime
    updated_at: datetime


class ParentRequestCreate(BaseModel):
    student_id: str
    request_type: ParentRequestType
    subject: str = Field(..., min_length=3, max_length=120)
    details: str = Field(..., min_length=5, max_length=1000)
    effective_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class ParentRequestUpdateAdmin(BaseModel):
    status: ParentRequestStatus
    admin_notes: Optional[str] = Field(None, max_length=500)


class ParentRequestOut(BaseModel):
    id: str
    school_id: str
    parent_id: str
    parent_name: Optional[str] = None
    student_id: str
    student_name: Optional[str] = None
    request_type: ParentRequestType
    subject: str
    details: str
    effective_date: Optional[str] = None
    status: ParentRequestStatus
    admin_notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class AuthorizedPickupCreate(BaseModel):
    student_id: str
    full_name: str = Field(..., min_length=2, max_length=120)
    relationship: str = Field(..., min_length=2, max_length=60)
    contact_number: str = Field(..., min_length=7, max_length=20)
    is_permanent: bool = False
    valid_from: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    valid_until: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    notes: Optional[str] = Field(None, max_length=250)


class AuthorizedPickupReviewAdmin(BaseModel):
    status: Literal["APPROVED", "REJECTED", "REVOKED"]
    admin_notes: Optional[str] = Field(None, max_length=300)


class AuthorizedPickupOut(BaseModel):
    id: str
    school_id: str
    parent_id: str
    student_id: str
    student_name: Optional[str] = None
    full_name: str
    relationship: str
    contact_number: str
    is_permanent: bool
    valid_from: Optional[str] = None
    valid_until: Optional[str] = None
    notes: Optional[str] = None
    status: Literal["PENDING", "APPROVED", "REJECTED", "REVOKED"]
    admin_notes: Optional[str] = None
    created_at: datetime
