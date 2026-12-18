from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, EmailStr, Field
from app.models.enums import AccountStatus


class ParentCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=150)
    mobile_number: str = Field(..., min_length=7, max_length=20)
    email: Optional[EmailStr] = None
    initial_password: str = Field(..., min_length=8, max_length=128)
    verified: bool = True
    linked_student_ids: List[str] = Field(default_factory=list)


class ParentUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=150)
    mobile_number: Optional[str] = Field(None, min_length=7, max_length=20)
    email: Optional[EmailStr] = None
    relationship: Optional[str] = Field(None, max_length=60)
    secondary_guardian_contact: Optional[str] = Field(None, max_length=30)
    emergency_contact: Optional[str] = Field(None, max_length=30)
    verified: Optional[bool] = None
    account_status: Optional[AccountStatus] = None


class LinkStudentsRequest(BaseModel):
    student_ids: List[str] = Field(default_factory=list)
    mode: str = Field(default="replace", pattern="^(replace|add|remove)$")


class ParentInviteOut(BaseModel):
    parent_id: str
    activation_token: str
    activation_url: str
    expires_at: datetime
    invitation_status: str = "PENDING"


class ParentOut(BaseModel):
    id: str
    user_id: str
    school_id: str
    full_name: str
    mobile_number: str
    email: Optional[str] = None
    relationship: Optional[str] = None
    secondary_guardian_contact: Optional[str] = None
    emergency_contact: Optional[str] = None
    verified: bool
    account_status: AccountStatus
    must_change_password: bool = False
    invitation_status: Optional[str] = None
    linked_student_ids: List[str] = Field(default_factory=list)
    linked_students_summary: List[dict] = Field(default_factory=list)
    created_at: Optional[datetime] = None
