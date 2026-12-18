from fastapi import APIRouter, Depends, Query
from app.database.mongodb import get_database
from app.dependencies.auth import get_current_user
from app.schemas.auth import UserMeOut
from app.schemas.common import PaginatedResponse
from app.schemas.notification import (
    NotificationOut,
    NotificationPreferencesOut,
    NotificationPreferencesUpdate,
)
from app.services import notification_service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=PaginatedResponse[NotificationOut])
async def list_notifications(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    unread_only: bool = False,
    current_user: UserMeOut = Depends(get_current_user),
):
    return await notification_service.list_user_notifications(
        current_user.school_id, current_user.id, page=page, page_size=page_size, unread_only=unread_only
    )


@router.get("/unread-count")
async def get_unread_count(current_user: UserMeOut = Depends(get_current_user)):
    count = await notification_service.get_unread_count(current_user.school_id, current_user.id)
    return {"unread_count": count}


@router.post("/{notification_id}/read", response_model=NotificationOut)
async def mark_read(notification_id: str, current_user: UserMeOut = Depends(get_current_user)):
    return await notification_service.mark_notification_read(current_user.school_id, current_user.id, notification_id)


@router.post("/read-all")
async def mark_all_read(current_user: UserMeOut = Depends(get_current_user)):
    modified = await notification_service.mark_all_read(current_user.school_id, current_user.id)
    return {"marked_read": modified}


@router.get("/preferences", response_model=NotificationPreferencesOut)
async def get_preferences(current_user: UserMeOut = Depends(get_current_user)):
    from bson import ObjectId

    db = get_database()
    return await notification_service.get_user_preferences(
        db, ObjectId(current_user.school_id), ObjectId(current_user.id)
    )


@router.put("/preferences", response_model=NotificationPreferencesOut)
async def update_preferences(
    payload: NotificationPreferencesUpdate,
    current_user: UserMeOut = Depends(get_current_user),
):
    return await notification_service.update_user_preferences(current_user.school_id, current_user.id, payload)
