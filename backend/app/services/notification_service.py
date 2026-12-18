import asyncio
import math
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Optional
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from app.core.exceptions import BadRequestException, NotFoundException
from app.core.logging import logger
from app.database.mongodb import get_database
from app.models.enums import AccountStatus, NotificationType, UserRole
from app.schemas.common import PaginatedResponse, serialize_doc
from app.schemas.notification import (
    NotificationOut,
    NotificationPreferencesOut,
    NotificationPreferencesUpdate,
)
from app.services.websocket_manager import ws_manager


class ExternalChannelProvider(ABC):
    """Extensible adapter for future FCM/Email/SMS delivery without coupling."""

    @abstractmethod
    async def send(self, recipient_user_id: str, title: str, message: str, metadata: dict) -> bool:
        pass


class InAppOnlyProvider(ExternalChannelProvider):
    async def send(self, recipient_user_id: str, title: str, message: str, metadata: dict) -> bool:
        return True


_default_channel_provider = InAppOnlyProvider()


async def get_user_preferences(db, school_id: ObjectId, user_id: ObjectId) -> NotificationPreferencesOut:
    doc = await db.notification_preferences.find_one({"school_id": school_id, "user_id": user_id})
    if not doc:
        return NotificationPreferencesOut()
    return NotificationPreferencesOut(
        in_app_enabled=bool(doc.get("in_app_enabled", True)),
        push_enabled=bool(doc.get("push_enabled", False)),
        email_enabled=bool(doc.get("email_enabled", False)),
        sms_enabled=bool(doc.get("sms_enabled", False)),
        muted_types=[NotificationType(t) for t in doc.get("muted_types", [])],
    )


async def update_user_preferences(
    school_id: str, user_id: str, payload: NotificationPreferencesUpdate
) -> NotificationPreferencesOut:
    db = get_database()
    sid, uid = ObjectId(school_id), ObjectId(user_id)
    now = datetime.now(timezone.utc)
    updates: dict[str, Any] = {"updated_at": now}
    if payload.in_app_enabled is not None:
        updates["in_app_enabled"] = payload.in_app_enabled
    if payload.push_enabled is not None:
        updates["push_enabled"] = payload.push_enabled
    if payload.email_enabled is not None:
        updates["email_enabled"] = payload.email_enabled
    if payload.sms_enabled is not None:
        updates["sms_enabled"] = payload.sms_enabled
    if payload.muted_types is not None:
        updates["muted_types"] = [t.value for t in payload.muted_types]

    await db.notification_preferences.update_one(
        {"school_id": sid, "user_id": uid},
        {"$set": updates, "$setOnInsert": {"school_id": sid, "user_id": uid, "created_at": now}},
        upsert=True,
    )
    return await get_user_preferences(db, sid, uid)


async def create_notification(
    db,
    school_id: ObjectId,
    recipient_user_id: ObjectId,
    notification_type: NotificationType,
    title: str,
    message: str,
    student_id: Optional[ObjectId] = None,
    trip_id: Optional[ObjectId] = None,
    dedup_key: Optional[str] = None,
    metadata: Optional[dict] = None,
) -> Optional[NotificationOut]:
    prefs = await get_user_preferences(db, school_id, recipient_user_id)
    if not prefs.in_app_enabled or notification_type in prefs.muted_types:
        return None

    now = datetime.now(timezone.utc)
    doc = {
        "school_id": school_id,
        "recipient_user_id": recipient_user_id,
        "student_id": student_id,
        "trip_id": trip_id,
        "notification_type": notification_type.value,
        "title": title,
        "message": message,
        "is_read": False,
        "read_at": None,
        "delivery_status": "DELIVERED",
        "retry_count": 0,
        "dedup_key": dedup_key,
        "metadata": metadata or {},
        "created_at": now,
    }
    try:
        res = await db.notifications.insert_one(doc)
        doc["_id"] = res.inserted_id
    except DuplicateKeyError:
        return None

    out = NotificationOut(**serialize_doc(doc))
    try:
        await ws_manager.broadcast_to_user(
            str(school_id),
            str(recipient_user_id),
            {"type": "NOTIFICATION_CREATED", "notification": out.model_dump(mode="json")},
        )
    except Exception as exc:
        logger.debug("WS notification push failed: %s", exc)
    return out


async def notify_parents_for_student(
    db,
    school_id: ObjectId,
    student_id: ObjectId,
    notification_type: NotificationType,
    title: str,
    message: str,
    trip_id: Optional[ObjectId] = None,
    dedup_prefix: Optional[str] = None,
    metadata: Optional[dict] = None,
) -> None:
    student = await db.students.find_one({"_id": student_id, "school_id": school_id}, {"parent_ids": 1})
    if not student or not student.get("parent_ids"):
        return
    parents = await db.parents.find(
        {"_id": {"$in": student["parent_ids"]}, "school_id": school_id, "account_status": AccountStatus.ACTIVE.value},
        {"user_id": 1},
    ).to_list(20)
    for p in parents:
        uid = p.get("user_id")
        if not uid:
            continue
        d_key = f"{dedup_prefix}:user:{str(uid)}" if dedup_prefix else None
        await create_notification(
            db=db,
            school_id=school_id,
            recipient_user_id=uid,
            notification_type=notification_type,
            title=title,
            message=message,
            student_id=student_id,
            trip_id=trip_id,
            dedup_key=d_key,
            metadata=metadata,
        )


async def notify_parents_for_trip(
    db,
    trip: dict,
    notification_type: NotificationType,
    title: str,
    message: str,
    dedup_prefix: Optional[str] = None,
) -> None:
    sid = trip["school_id"]
    t_oid = trip["_id"]
    att_docs = await db.trip_attendance.find({"school_id": sid, "trip_id": t_oid}, {"student_id": 1}).to_list(300)
    for a in att_docs:
        st_id = a["student_id"]
        d_pref = f"{dedup_prefix}:st:{str(st_id)}" if dedup_prefix else None
        await notify_parents_for_student(
            db=db,
            school_id=sid,
            student_id=st_id,
            notification_type=notification_type,
            title=title,
            message=message,
            trip_id=t_oid,
            dedup_prefix=d_pref,
        )


async def notify_school_admins(
    db,
    school_id: ObjectId,
    notification_type: NotificationType,
    title: str,
    message: str,
    trip_id: Optional[ObjectId] = None,
    dedup_prefix: Optional[str] = None,
    metadata: Optional[dict] = None,
) -> None:
    admins = await db.users.find(
        {"school_id": school_id, "role": UserRole.SCHOOL_ADMIN.value, "account_status": AccountStatus.ACTIVE.value},
        {"_id": 1},
    ).to_list(50)
    for adm in admins:
        d_key = f"{dedup_prefix}:admin:{str(adm['_id'])}" if dedup_prefix else None
        await create_notification(
            db=db,
            school_id=school_id,
            recipient_user_id=adm["_id"],
            notification_type=notification_type,
            title=title,
            message=message,
            trip_id=trip_id,
            dedup_key=d_key,
            metadata=metadata,
        )


def dispatch_background_notification(coro) -> None:
    """Schedules notification coroutine safely without blocking critical trip/GPS paths."""
    try:
        loop = asyncio.get_running_loop()
        task = loop.create_task(coro)
        task.add_done_callback(lambda t: logger.debug("Background notification error: %s", t.exception()) if t.exception() else None)
    except RuntimeError:
        pass


async def list_user_notifications(
    school_id: str,
    user_id: str,
    page: int = 1,
    page_size: int = 20,
    unread_only: bool = False,
) -> PaginatedResponse[NotificationOut]:
    db = get_database()
    query: dict[str, Any] = {"school_id": ObjectId(school_id), "recipient_user_id": ObjectId(user_id)}
    if unread_only:
        query["is_read"] = False

    total = await db.notifications.count_documents(query)
    skip = (page - 1) * page_size
    docs = await db.notifications.find(query).sort("created_at", -1).skip(skip).limit(page_size).to_list(page_size)
    return PaginatedResponse(
        items=[NotificationOut(**serialize_doc(d)) for d in docs],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


async def get_unread_count(school_id: str, user_id: str) -> int:
    db = get_database()
    return await db.notifications.count_documents(
        {"school_id": ObjectId(school_id), "recipient_user_id": ObjectId(user_id), "is_read": False}
    )


async def mark_notification_read(school_id: str, user_id: str, notification_id: str) -> NotificationOut:
    if not ObjectId.is_valid(notification_id):
        raise BadRequestException("Invalid notification ID")
    db = get_database()
    now = datetime.now(timezone.utc)
    res = await db.notifications.find_one_and_update(
        {"_id": ObjectId(notification_id), "school_id": ObjectId(school_id), "recipient_user_id": ObjectId(user_id)},
        {"$set": {"is_read": True, "read_at": now}},
        return_document=True,
    )
    if not res:
        raise NotFoundException("Notification not found")
    return NotificationOut(**serialize_doc(res))


async def mark_all_read(school_id: str, user_id: str) -> int:
    db = get_database()
    now = datetime.now(timezone.utc)
    res = await db.notifications.update_many(
        {"school_id": ObjectId(school_id), "recipient_user_id": ObjectId(user_id), "is_read": False},
        {"$set": {"is_read": True, "read_at": now}},
    )
    return res.modified_count
