from fastapi import APIRouter, Depends
from app.dependencies.auth import require_parent
from app.schemas.auth import UserMeOut
from app.services import portal_service

router = APIRouter(prefix="/parent", tags=["Parent Portal"])


@router.get("/dashboard")
async def parent_dashboard(current_user: UserMeOut = Depends(require_parent)):
    return await portal_service.get_parent_dashboard_data(current_user)


@router.get("/my-children")
async def parent_children(current_user: UserMeOut = Depends(require_parent)):
    data = await portal_service.get_parent_dashboard_data(current_user)
    return {"items": data["children"]}


@router.get("/children/{student_id}/transport")
async def parent_child_transport(student_id: str, current_user: UserMeOut = Depends(require_parent)):
    return await portal_service.get_parent_child_transport(current_user, student_id)


@router.get("/children/{student_id}/live-tracking")
async def parent_child_live_tracking(student_id: str, current_user: UserMeOut = Depends(require_parent)):
    return await portal_service.get_parent_child_transport(current_user, student_id)
