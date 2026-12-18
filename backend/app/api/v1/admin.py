import math
from bson import ObjectId
from fastapi import APIRouter, Depends, Query
from app.database.mongodb import get_database
from app.dependencies.auth import require_school_admin
from app.integrations.maps.geocoding import geocode_address_cached
from app.schemas.auth import UserMeOut
from app.schemas.common import AuditLogOut, PaginatedResponse, serialize_doc
from app.schemas.school import DashboardStatsOut, SchoolOut, SchoolUpdate
from app.services import school_service

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/dashboard/stats", response_model=DashboardStatsOut)
async def get_dashboard_stats(current_user: UserMeOut = Depends(require_school_admin)):
    return await school_service.get_dashboard_stats(current_user.school_id)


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
