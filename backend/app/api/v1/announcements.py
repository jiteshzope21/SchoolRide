from datetime import datetime, timezone
from typing import List, Optional
from bson import ObjectId
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from app.core.exceptions import BadRequestException, NotFoundException
from app.database.mongodb import get_database
from app.dependencies.auth import get_current_user, require_roles
from app.models.enums import AccountStatus, NotificationType, UserRole
from app.schemas.auth import UserMeOut
from app.services.audit_service import record_audit_log
from app.services.notification_service import create_notification, dispatch_background_notification

router = APIRouter(prefix="/announcements", tags=["Communication & Alerts"])


class AnnouncementCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    message: str = Field(..., min_length=2, max_length=2000)
    category: str = Field(default="GENERAL")  # HOLIDAY | CLOSURE | ROUTE_CHANGE | POLICY | GENERAL
    target_roles: List[UserRole] = Field(default_factory=lambda: [UserRole.PARENT, UserRole.DRIVER])


def _serialize_announcement(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "school_id": str(doc["school_id"]),
        "title": doc["title"],
        "message": doc["message"],
        "category": doc.get("category", "GENERAL"),
        "target_roles": doc.get("target_roles", []),
        "created_at": doc["created_at"].isoformat() if hasattr(doc.get("created_at"), "isoformat") else doc.get("created_at"),
    }


@router.get("")
async def list_announcements(
    category: Optional[str] = Query(default=None),
    actor: UserMeOut = Depends(get_current_user),
):
    db = get_database()
    sid = ObjectId(actor.school_id)
    q: dict = {"school_id": sid, "active": True}
    if actor.role != UserRole.SCHOOL_ADMIN:
        q["target_roles"] = actor.role.value
    if category:
        q["category"] = category
    docs = await db.announcements.find(q).sort("created_at", -1).to_list(100)
    return {"items": [_serialize_announcement(d) for d in docs]}


@router.post("")
async def create_announcement(
    payload: AnnouncementCreate,
    actor: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN)),
):
    db = get_database()
    sid = ObjectId(actor.school_id)
    now = datetime.now(timezone.utc)
    roles_str = [r.value for r in payload.target_roles] or [UserRole.PARENT.value]
    doc = {
        "school_id": sid,
        "title": payload.title.strip(),
        "message": payload.message.strip(),
        "category": payload.category.strip().upper(),
        "target_roles": roles_str,
        "active": True,
        "created_by_user_id": ObjectId(actor.id),
        "created_at": now,
    }
    res = await db.announcements.insert_one(doc)
    doc["_id"] = res.inserted_id

    await record_audit_log(
        action="ANNOUNCEMENT_CREATED",
        entity_type="announcement",
        entity_id=str(res.inserted_id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=actor.school_id,
        metadata={"category": doc["category"], "target_roles": roles_str},
    )

    async def _fanout():
        users = await db.users.find(
            {"school_id": sid, "role": {"$in": roles_str}, "account_status": AccountStatus.ACTIVE.value},
            {"_id": 1},
        ).to_list(500)
        for u in users:
            await create_notification(
                db=db,
                school_id=sid,
                recipient_user_id=u["_id"],
                notification_type=NotificationType.TRIP_SCHEDULED,
                title=f"[{doc['category']}] {doc['title']}",
                message=doc["message"],
                dedup_key=f"ann:{str(res.inserted_id)}:user:{str(u['_id'])}",
            )

    dispatch_background_notification(_fanout())
    return _serialize_announcement(doc)


@router.delete("/{announcement_id}")
async def delete_announcement(
    announcement_id: str,
    actor: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN)),
):
    if not ObjectId.is_valid(announcement_id):
        raise BadRequestException("Invalid announcement_id")
    db = get_database()
    res = await db.announcements.update_one(
        {"_id": ObjectId(announcement_id), "school_id": ObjectId(actor.school_id)},
        {"$set": {"active": False, "updated_at": datetime.now(timezone.utc)}},
    )
    if res.matched_count == 0:
        raise NotFoundException("Announcement not found")
    return {"deleted": True}


@router.get("/operational-alerts")
async def get_operational_alerts(
    actor: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN)),
):
    db = get_database()
    sid = ObjectId(actor.school_id)
    alerts = []

    async for em in db.emergencies.find({"school_id": sid, "status": {"$in": ["OPEN", "ACKNOWLEDGED", "INVESTIGATING"]}}).sort("created_at", -1).limit(50):
        alerts.append({
            "id": f"em:{str(em['_id'])}",
            "source": "EMERGENCY",
            "severity": em.get("severity", "CRITICAL"),
            "title": f"Emergency: {em.get('category', 'INCIDENT')}",
            "explanation": em.get("description") or "Active emergency incident requires attention.",
            "recommended_action": "Open Emergencies & SOS to acknowledge and assign a responder.",
            "vehicle_id": str(em["vehicle_id"]) if em.get("vehicle_id") else None,
            "trip_id": str(em["trip_id"]) if em.get("trip_id") else None,
            "status": em.get("status"),
            "timestamp": em["created_at"].isoformat() if hasattr(em.get("created_at"), "isoformat") else em.get("created_at"),
        })

    async for sf in db.driving_safety_events.find({"school_id": sid, "status": {"$in": ["OPEN", "ACKNOWLEDGED"]}}).sort("last_observed_at", -1).limit(50):
        alerts.append({
            "id": f"sf:{str(sf['_id'])}",
            "source": "SAFETY",
            "severity": sf.get("severity", "MEDIUM"),
            "title": sf.get("title") or sf.get("event_type"),
            "explanation": sf.get("explanation") or "",
            "recommended_action": "Review potential safety event in Safety Events dashboard.",
            "vehicle_id": str(sf["vehicle_id"]),
            "trip_id": str(sf["trip_id"]) if sf.get("trip_id") else None,
            "status": sf.get("status"),
            "timestamp": sf["last_observed_at"].isoformat() if hasattr(sf.get("last_observed_at"), "isoformat") else sf.get("last_observed_at"),
        })

    async for dh in db.device_health_events.find({"school_id": sid, "status": "OPEN"}).sort("opened_at", -1).limit(50):
        alerts.append({
            "id": f"dh:{str(dh['_id'])}",
            "source": "GPS_HEALTH",
            "severity": "HIGH" if dh.get("health_status") == "OFFLINE" else "MEDIUM",
            "title": f"GPS {dh.get('health_status')}",
            "explanation": dh.get("reason") or "",
            "recommended_action": "Inspect vehicle GPS connectivity in GPS Health dashboard.",
            "vehicle_id": str(dh["vehicle_id"]),
            "trip_id": None,
            "status": dh.get("status"),
            "timestamp": dh["opened_at"].isoformat() if hasattr(dh.get("opened_at"), "isoformat") else dh.get("opened_at"),
        })

    return {"total": len(alerts), "items": alerts}
