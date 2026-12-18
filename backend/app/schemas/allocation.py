from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, Field
from app.models.enums import AllocationStatus, RecurrencePattern


class AllocationCreate(BaseModel):
    student_id: str
    vehicle_id: str
    afternoon_vehicle_id: Optional[str] = None
    morning_route_id: Optional[str] = None
    morning_stop_id: Optional[str] = None
    afternoon_route_id: Optional[str] = None
    afternoon_stop_id: Optional[str] = None
    effective_date: Optional[date] = None
    morning_enabled: bool = True
    afternoon_enabled: bool = True
    recurrence_pattern: RecurrencePattern = RecurrencePattern.SCHOOL_WORKING_DAY
    custom_weekdays: List[str] = Field(default_factory=list)
    effective_start_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    effective_end_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    special_instructions: Optional[str] = Field(None, max_length=300)


class BulkAllocationCreate(BaseModel):
    student_ids: List[str] = Field(..., min_length=1)
    vehicle_id: str
    afternoon_vehicle_id: Optional[str] = None
    morning_route_id: Optional[str] = None
    morning_stop_id: Optional[str] = None
    afternoon_route_id: Optional[str] = None
    afternoon_stop_id: Optional[str] = None
    effective_date: Optional[date] = None
    morning_enabled: bool = True
    afternoon_enabled: bool = True
    recurrence_pattern: RecurrencePattern = RecurrencePattern.SCHOOL_WORKING_DAY
    custom_weekdays: List[str] = Field(default_factory=list)
    effective_start_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    effective_end_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    special_instructions: Optional[str] = Field(None, max_length=300)


class AllocationUpdate(BaseModel):
    vehicle_id: Optional[str] = None
    afternoon_vehicle_id: Optional[str] = None
    morning_route_id: Optional[str] = None
    morning_stop_id: Optional[str] = None
    afternoon_route_id: Optional[str] = None
    afternoon_stop_id: Optional[str] = None
    allocation_status: Optional[AllocationStatus] = None
    effective_date: Optional[date] = None
    morning_enabled: Optional[bool] = None
    afternoon_enabled: Optional[bool] = None
    recurrence_pattern: Optional[RecurrencePattern] = None
    custom_weekdays: Optional[List[str]] = None
    effective_start_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    effective_end_date: Optional[str] = Field(None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    special_instructions: Optional[str] = Field(None, max_length=300)


class AllocationOut(BaseModel):
    id: str
    school_id: str
    student_id: str
    student_summary: Optional[dict] = None
    vehicle_id: str
    vehicle_summary: Optional[dict] = None
    afternoon_vehicle_id: Optional[str] = None
    morning_route_id: Optional[str] = None
    morning_route_summary: Optional[dict] = None
    morning_stop_id: Optional[str] = None
    morning_stop_summary: Optional[dict] = None
    afternoon_route_id: Optional[str] = None
    afternoon_route_summary: Optional[dict] = None
    afternoon_stop_id: Optional[str] = None
    afternoon_stop_summary: Optional[dict] = None
    allocation_status: AllocationStatus
    effective_date: Optional[str] = None
    morning_enabled: bool = True
    afternoon_enabled: bool = True
    recurrence_pattern: RecurrencePattern = RecurrencePattern.SCHOOL_WORKING_DAY
    custom_weekdays: List[str] = Field(default_factory=list)
    effective_start_date: Optional[str] = None
    effective_end_date: Optional[str] = None
    special_instructions: Optional[str] = None
    created_at: Optional[datetime] = None
