from typing import Optional
from pydantic import BaseModel, EmailStr, Field
from app.models.enums import AccountStatus, UserRole


class LoginRequest(BaseModel):
    role: UserRole
    identifier: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class UserMeOut(BaseModel):
    id: str
    school_id: str
    school_name: Optional[str] = None
    role: UserRole
    full_name: str
    email: Optional[str] = None
    mobile_number: Optional[str] = None
    account_status: AccountStatus
    must_change_password: bool = False


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserMeOut


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8, max_length=128)


class ResetPasswordRequest(BaseModel):
    new_password: str = Field(..., min_length=8, max_length=128)


class ActivateParentRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)


class ActivationStatusOut(BaseModel):
    valid: bool
    full_name: Optional[str] = None
    mobile_number: Optional[str] = None
    school_name: Optional[str] = None
    expires_at: Optional[str] = None
    reason: Optional[str] = None
