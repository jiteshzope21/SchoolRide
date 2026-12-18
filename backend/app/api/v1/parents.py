from typing import Optional
from fastapi import APIRouter, Depends, Query
from app.dependencies.auth import require_school_admin
from app.schemas.auth import ResetPasswordRequest, UserMeOut
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.parent import LinkStudentsRequest, ParentCreate, ParentInviteOut, ParentOut, ParentUpdate
from app.services import parent_service

router = APIRouter(prefix="/parents", tags=["Parents"])


@router.get("", response_model=PaginatedResponse[ParentOut])
async def list_parents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await parent_service.list_parents(current_user.school_id, page=page, page_size=page_size, search=search)


@router.post("", response_model=ParentOut, status_code=201)
async def create_parent(payload: ParentCreate, current_user: UserMeOut = Depends(require_school_admin)):
    return await parent_service.create_parent(current_user.school_id, payload, current_user)


@router.get("/{parent_id}", response_model=ParentOut)
async def get_parent(parent_id: str, current_user: UserMeOut = Depends(require_school_admin)):
    return await parent_service.get_parent(current_user.school_id, parent_id)


@router.put("/{parent_id}", response_model=ParentOut)
async def update_parent(
    parent_id: str,
    payload: ParentUpdate,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await parent_service.update_parent(current_user.school_id, parent_id, payload, current_user)


@router.post("/{parent_id}/students", response_model=ParentOut)
async def link_students(
    parent_id: str,
    payload: LinkStudentsRequest,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await parent_service.link_parent_students(current_user.school_id, parent_id, payload, current_user)


@router.post("/{parent_id}/reset-password", response_model=MessageResponse)
async def reset_password(
    parent_id: str,
    payload: ResetPasswordRequest,
    current_user: UserMeOut = Depends(require_school_admin),
):
    await parent_service.reset_parent_password(current_user.school_id, parent_id, payload.new_password, current_user)
    return MessageResponse(message="Parent password reset successfully")


@router.post("/{parent_id}/invite", response_model=ParentInviteOut)
async def issue_invitation(parent_id: str, current_user: UserMeOut = Depends(require_school_admin)):
    return await parent_service.issue_parent_invitation(current_user.school_id, parent_id, current_user)


@router.delete("/{parent_id}", response_model=MessageResponse)
async def deactivate_parent(parent_id: str, current_user: UserMeOut = Depends(require_school_admin)):
    await parent_service.deactivate_parent(current_user.school_id, parent_id, current_user)
    return MessageResponse(message="Parent deactivated successfully")
