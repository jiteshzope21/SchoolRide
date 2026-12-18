import math
from typing import List, Optional
from bson import ObjectId
from fastapi import APIRouter, Body, Depends, File, Query, UploadFile
from app.database.mongodb import get_database
from app.dependencies.auth import require_school_admin
from app.integrations.maps.geocoding import geocode_address_cached
from app.schemas.auth import UserMeOut
from app.schemas.common import AuditLogOut, MessageResponse, PaginatedResponse, serialize_doc
from app.schemas.parent_self_service import (
    AuthorizedPickupOut,
    AuthorizedPickupReviewAdmin,
    ParentRequestOut,
    ParentRequestUpdateAdmin,
    TransportIntentionOut,
    TransportIntentionUpsert,
)
from app.schemas.school import DashboardStatsOut, SchoolOut, SchoolUpdate
from app.services import calendar_service, operations_service, parent_self_service, scheduler_service, school_service

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/dashboard/stats", response_model=DashboardStatsOut)
async def get_dashboard_stats(current_user: UserMeOut = Depends(require_school_admin)):
    return await school_service.get_dashboard_stats(current_user.school_id)


@router.get("/operations-summary")
async def get_operations_summary(current_user: UserMeOut = Depends(require_school_admin)):
    return await operations_service.get_daily_operations_summary(current_user.school_id)


@router.get("/school", response_model=SchoolOut)
async def get_school_settings(current_user: UserMeOut = Depends(require_school_admin)):
    return await school_service.get_school(current_user.school_id)


@router.put("/school", response_model=SchoolOut)
async def update_school_settings(
    payload: SchoolUpdate,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await school_service.update_school(current_user.school_id, payload, current_user)


@router.get("/geocode")
async def geocode_address(
    address: str = Query(..., min_length=3, max_length=400),
    current_user: UserMeOut = Depends(require_school_admin),
):
    result = await geocode_address_cached(address)
    if not result:
        return {"found": False, "result": None}
    return {"found": True, "result": result.model_dump()}


@router.get("/audit-logs", response_model=PaginatedResponse[AuditLogOut])
async def list_audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    current_user: UserMeOut = Depends(require_school_admin),
):
    db = get_database()
    query = {"school_id": ObjectId(current_user.school_id)}
    total = await db.audit_logs.count_documents(query)
    skip = (page - 1) * page_size
    docs = await db.audit_logs.find(query).sort("timestamp", -1).skip(skip).limit(page_size).to_list(page_size)
    items = [AuditLogOut(**serialize_doc(d)) for d in docs]
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


@router.get("/parent-requests", response_model=List[ParentRequestOut])
async def list_admin_parent_requests(
    status: Optional[str] = None,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await parent_self_service.admin_list_parent_requests(current_user.school_id, status)


@router.put("/parent-requests/{request_id}", response_model=ParentRequestOut)
async def review_admin_parent_request(
    request_id: str,
    payload: ParentRequestUpdateAdmin,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await parent_self_service.admin_review_parent_request(current_user.school_id, request_id, payload, current_user)


@router.get("/authorized-pickups", response_model=List[AuthorizedPickupOut])
async def list_admin_authorized_pickups(
    status: Optional[str] = None,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await parent_self_service.admin_list_authorized_pickups(current_user.school_id, status)


@router.put("/authorized-pickups/{pickup_id}", response_model=AuthorizedPickupOut)
async def review_admin_authorized_pickup(
    pickup_id: str,
    payload: AuthorizedPickupReviewAdmin,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await parent_self_service.admin_review_authorized_pickup(current_user.school_id, pickup_id, payload, current_user)


@router.put("/transport-intentions/{student_id}", response_model=TransportIntentionOut)
async def override_transport_intention(
    student_id: str,
    payload: TransportIntentionUpsert,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await parent_self_service.admin_override_transport_intention(current_user.school_id, student_id, payload, current_user)


@router.get("/calendar")
async def list_calendar_events(
    month: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"),
    year: Optional[str] = Query(None, pattern=r"^\d{4}$"),
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await calendar_service.list_calendar_events(current_user.school_id, month=month, year=year)


@router.post("/calendar")
async def upsert_calendar_event(
    payload: dict = Body(...),
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await calendar_service.upsert_calendar_event(
        current_user.school_id,
        payload["date"],
        payload.get("title", "Holiday"),
        payload.get("event_type", "HOLIDAY"),
        bool(payload.get("confirm_cancel_trips", False)),
        current_user,
    )


@router.post("/calendar/range")
async def create_vacation_range(
    payload: dict = Body(...),
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await calendar_service.create_vacation_range(
        current_user.school_id,
        payload["start_date"],
        payload["end_date"],
        payload.get("title", "Vacation"),
        payload.get("event_type", "VACATION"),
        bool(payload.get("confirm_cancel_trips", False)),
        current_user,
    )


@router.post("/calendar/import-csv")
async def import_calendar_csv(
    file: UploadFile = File(...),
    current_user: UserMeOut = Depends(require_school_admin),
):
    content = (await file.read()).decode("utf-8-sig", errors="replace")
    return await calendar_service.import_calendar_csv(current_user.school_id, content, current_user)


@router.delete("/calendar/{date_str}", response_model=MessageResponse)
async def delete_calendar_event(date_str: str, current_user: UserMeOut = Depends(require_school_admin)):
    await calendar_service.delete_calendar_event(current_user.school_id, date_str, current_user)
    return MessageResponse(message="Calendar event removed")


@router.get("/scheduler/status")
async def scheduler_status(current_user: UserMeOut = Depends(require_school_admin)):
    return await scheduler_service.get_scheduler_status()
