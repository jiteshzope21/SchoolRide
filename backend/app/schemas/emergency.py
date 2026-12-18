from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, Field
from app.models.enums import EmergencyCategory, EmergencySeverity, EmergencyStatus


class DriverSOSRequest(BaseModel):
    trip_id: Optional[str] = None
    category: EmergencyCategory = EmergencyCategory.OTHER
    severity: EmergencySeverity = EmergencySeverity.CRITICAL
    description: Optional[str] = Field(None, max_length=500)
    idempotency_key: Optional[str] = Field(None, max_length=100)


class ParentConcernRequest(BaseModel):
    student_id: str
    category: EmergencyCategory = EmergencyCategory.DELAY_CONCERN
    severity: EmergencySeverity = EmergencySeverity.HIGH
    description: str = Field(..., min_length=3, max_length=500)
    idempotency_key: Optional[str] = Field(None, max_length=100)


class EmergencyUpdateRequest(BaseModel):
    status: Optional[EmergencyStatus] = None
    assigned_admin_id: Optional[str] = None
    investigation_note: Optional[str] = Field(None, max_length=500)
    resolution_notes: Optional[str] = Field(None, max_length=500)


class EmergencyEventOut(BaseModel):
    id: str
    school_id: str
    source_role: str
    reported_by_user_id: str
    reported_by_name: str
    trip_id: Optional[str] = None
    vehicle_id: Optional[str] = None
    vehicle_registration: Optional[str] = None
    driver_id: Optional[str] = None
    student_id: Optional[str] = None
    student_name: Optional[str] = None
    category: EmergencyCategory
    severity: EmergencySeverity
    status: EmergencyStatus
    description: Optional[str] = None
    last_known_location: Optional[dict[str, Any]] = None
    assigned_admin_id: Optional[str] = None
    assigned_admin_name: Optional[str] = None
    escalated: bool = False
    escalated_at: Optional[datetime] = None
    acknowledged_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    resolution_notes: Optional[str] = None
    notes_history: List[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
