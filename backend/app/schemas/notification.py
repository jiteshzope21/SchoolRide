from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, Field
from app.models.enums import NotificationType


class NotificationOut(BaseModel):
    id: str
    school_id: str
    recipient_user_id: str
    student_id: Optional[str] = None
    trip_id: Optional[str] = None
    notification_type: NotificationType
    title: str
    message: str
    is_read: bool = False
    read_at: Optional[datetime] = None
    delivery_status: str = "DELIVERED"
    retry_count: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class NotificationPreferencesOut(BaseModel):
    in_app_enabled: bool = True
    push_enabled: bool = False
    email_enabled: bool = False
    sms_enabled: bool = False
    muted_types: List[NotificationType] = Field(default_factory=list)


class NotificationPreferencesUpdate(BaseModel):
    in_app_enabled: Optional[bool] = None
    push_enabled: Optional[bool] = None
    email_enabled: Optional[bool] = None
    sms_enabled: Optional[bool] = None
    muted_types: Optional[List[NotificationType]] = None
