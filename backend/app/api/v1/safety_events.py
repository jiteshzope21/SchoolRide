from typing import Optional
from fastapi import APIRouter, Depends, Query
from app.dependencies.auth import require_roles
from app.models.enums import UserRole
from app.schemas.auth import UserMeOut
from app.services.safety_service import SafetyEventReviewRequest, list_safety_events, review_safety_event

router = APIRouter(prefix="/safety-events", tags=["Driving Safety Events"])


@router.get("")
async def get_safety_events(
    status: Optional[str] = Query(default=None),
    event_type: Optional[str] = Query(default=None),
    vehicle_id: Optional[str] = Query(default=None),
    actor: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN)),
):
    return await list_safety_events(actor.school_id, status=status, event_type=event_type, vehicle_id=vehicle_id)


@router.patch("/{event_id}")
async def update_safety_event(
    event_id: str,
    payload: SafetyEventReviewRequest,
    actor: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN)),
):
    return await review_safety_event(actor.school_id, event_id, payload, actor)
