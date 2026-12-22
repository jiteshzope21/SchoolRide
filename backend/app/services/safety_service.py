from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo
from bson import ObjectId
from pydantic import BaseModel
from app.core.config import get_settings
from app.core.exceptions import BadRequestException, NotFoundException
from app.database.mongodb import get_database
from app.models.enums import NotificationType, SafetyEventStatus, SafetyEventType, TripStatus
from app.schemas.auth import UserMeOut
from app.services.audit_service import record_audit_log
from app.services.geofence_service import haversine_meters
from app.services.notification_service import dispatch_background_notification, notify_school_admins


class SafetyEventReviewRequest(BaseModel):
    status: SafetyEventStatus
    review_note: Optional[str] = None


def _serialize_safety_event(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "school_id": str(doc["school_id"]),
        "vehicle_id": str(doc["vehicle_id"]),
        "trip_id": str(doc["trip_id"]) if doc.get("trip_id") else None,
        "driver_id": str(doc["driver_id"]) if doc.get("driver_id") else None,
        "event_type": doc["event_type"],
        "severity": doc.get("severity", "MEDIUM"),
        "status": doc.get("status", SafetyEventStatus.OPEN.value),
        "title": doc.get("title"),
        "explanation": doc.get("explanation"),
        "latitude": doc.get("latitude"),
        "longitude": doc.get("longitude"),
        "max_observed_speed_kmh": doc.get("max_observed_speed_kmh"),
        "duration_seconds": doc.get("duration_seconds"),
        "reading_count": doc.get("reading_count", 1),
        "started_at": doc["started_at"].isoformat() if hasattr(doc.get("started_at"), "isoformat") else doc.get("started_at"),
        "last_observed_at": doc["last_observed_at"].isoformat() if hasattr(doc.get("last_observed_at"), "isoformat") else doc.get("last_observed_at"),
        "review_note": doc.get("review_note"),
        "reviewed_at": doc["reviewed_at"].isoformat() if hasattr(doc.get("reviewed_at"), "isoformat") else doc.get("reviewed_at"),
    }


async def _upsert_open_safety_event(
    db,
    school_id: ObjectId,
    vehicle_id: ObjectId,
    trip_id: Optional[ObjectId],
    driver_id: Optional[ObjectId],
    event_type: SafetyEventType,
    severity: str,
    title: str,
    explanation: str,
    lat: float,
    lng: float,
    now: datetime,
    max_speed: Optional[float] = None,
    duration_seconds: Optional[float] = None,
) -> None:
    query = {
        "school_id": school_id,
        "vehicle_id": vehicle_id,
        "event_type": event_type.value,
        "status": {"$in": [SafetyEventStatus.OPEN.value, SafetyEventStatus.ACKNOWLEDGED.value]},
    }
    if trip_id:
        query["trip_id"] = trip_id

    existing = await db.driving_safety_events.find_one(query)
    if existing:
        updates: dict = {
            "last_observed_at": now,
            "latitude": lat,
            "longitude": lng,
            "explanation": explanation,
            "updated_at": now,
        }
        if max_speed is not None:
            prev_max = existing.get("max_observed_speed_kmh") or 0.0
            updates["max_observed_speed_kmh"] = max(prev_max, round(max_speed, 1))
        if duration_seconds is not None:
            updates["duration_seconds"] = round(duration_seconds, 1)
        await db.driving_safety_events.update_one(
            {"_id": existing["_id"]},
            {"$set": updates, "$inc": {"reading_count": 1}},
        )
        return

    doc = {
        "school_id": school_id,
        "vehicle_id": vehicle_id,
        "trip_id": trip_id,
        "driver_id": driver_id,
        "event_type": event_type.value,
        "severity": severity,
        "status": SafetyEventStatus.OPEN.value,
        "title": title,
        "explanation": explanation,
        "latitude": lat,
        "longitude": lng,
        "max_observed_speed_kmh": round(max_speed, 1) if max_speed is not None else None,
        "duration_seconds": round(duration_seconds, 1) if duration_seconds is not None else None,
        "reading_count": 1,
        "started_at": now,
        "last_observed_at": now,
        "created_at": now,
        "updated_at": now,
    }
    await db.driving_safety_events.insert_one(doc)
    dispatch_background_notification(
        notify_school_admins(
            db,
            school_id,
            NotificationType.BUS_DELAYED,
            title,
            explanation,
            trip_id=trip_id,
            dedup_prefix=f"safety:{str(vehicle_id)}:{event_type.value}:{now.strftime('%Y%m%d%H')}",
        )
    )


async def evaluate_driving_safety(
    db,
    school_id: ObjectId,
    vehicle_id: ObjectId,
    trip: Optional[dict],
    driver_id: Optional[ObjectId],
    lat: float,
    lng: float,
    speed_kmh: Optional[float],
    accuracy: Optional[float],
    recorded_at: datetime,
) -> None:
    settings = get_settings()
    if accuracy is not None and accuracy > settings.GPS_MIN_ACCURACY_METERS:
        return

    # Ignore physically implausible GPS speed spikes (> 160 km/h)
    if speed_kmh is not None and speed_kmh > 160.0:
        return

    trip_id = trip["_id"] if trip else None
    state = await db.vehicle_safety_state.find_one({"school_id": school_id, "vehicle_id": vehicle_id}) or {}
    speed_count = int(state.get("speeding_consecutive_count", 0))
    idle_started_at = state.get("idle_started_at")
    idle_lat = state.get("idle_lat")
    idle_lng = state.get("idle_lng")

    # 1. Sustained Speeding Check
    if speed_kmh is not None and speed_kmh > settings.SAFETY_SPEEDING_THRESHOLD_KMH:
        speed_count += 1
        if speed_count >= settings.SAFETY_SPEEDING_CONSECUTIVE_READINGS:
            await _upsert_open_safety_event(
                db=db,
                school_id=school_id,
                vehicle_id=vehicle_id,
                trip_id=trip_id,
                driver_id=driver_id,
                event_type=SafetyEventType.SPEEDING,
                severity="HIGH",
                title="Potential safety event detected: Sustained Speeding",
                explanation=(
                    f"Potential safety event detected: vehicle recorded {round(speed_kmh, 1)} km/h "
                    f"across {speed_count} consecutive valid GPS readings "
                    f"(threshold: {settings.SAFETY_SPEEDING_THRESHOLD_KMH} km/h)."
                ),
                lat=lat,
                lng=lng,
                now=recorded_at,
                max_speed=speed_kmh,
            )
    else:
        speed_count = 0

    # 2. Excessive Idling / Unusual Stop Check (only on IN_PROGRESS trips, not PAUSED)
    if trip and trip.get("status") == TripStatus.IN_PROGRESS.value and (speed_kmh is None or speed_kmh < 2.0):
        if idle_started_at and idle_lat is not None and idle_lng is not None:
            moved_m = haversine_meters(float(idle_lat), float(idle_lng), lat, lng)
            if moved_m <= 25.0:
                idle_anchor = idle_started_at if idle_started_at.tzinfo else idle_started_at.replace(tzinfo=timezone.utc)
                idle_secs = (recorded_at - idle_anchor).total_seconds()
                if idle_secs >= settings.SAFETY_IDLING_THRESHOLD_SECONDS:
                    near_approved_zone = False
                    stops = await db.route_stops.find(
                        {"route_id": trip["route_id"], "school_id": school_id}, {"location": 1}
                    ).to_list(200)
                    for stp in stops:
                        sc = stp["location"]["coordinates"]
                        if haversine_meters(lat, lng, sc[1], sc[0]) <= 120.0:
                            near_approved_zone = True
                            break
                    if not near_approved_zone:
                        mins = round(idle_secs / 60.0, 1)
                        await _upsert_open_safety_event(
                            db=db,
                            school_id=school_id,
                            vehicle_id=vehicle_id,
                            trip_id=trip_id,
                            driver_id=driver_id,
                            event_type=SafetyEventType.EXCESSIVE_IDLING,
                            severity="MEDIUM",
                            title="Potential safety event detected: Extended Stationary Period",
                            explanation=(
                                f"Potential safety event detected: vehicle stationary outside approved stop zones "
                                f"for {mins} minutes while trip is in progress."
                            ),
                            lat=lat,
                            lng=lng,
                            now=recorded_at,
                            duration_seconds=idle_secs,
                        )
            else:
                idle_started_at = recorded_at
                idle_lat, idle_lng = lat, lng
        else:
            idle_started_at = recorded_at
            idle_lat, idle_lng = lat, lng
    else:
        idle_started_at = None
        idle_lat, idle_lng = None, None

    # 3. Out-of-Operating-Hours Movement Check
    if speed_kmh is not None and speed_kmh > 10.0:
        school = await db.schools.find_one({"_id": school_id}, {"configuration": 1})
        tz_name = ((school or {}).get("configuration") or {}).get("timezone") or "UTC"
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = timezone.utc
        local_hour = recorded_at.astimezone(tz).hour
        if local_hour < settings.SAFETY_OPERATING_START_HOUR or local_hour >= settings.SAFETY_OPERATING_END_HOUR:
            await _upsert_open_safety_event(
                db=db,
                school_id=school_id,
                vehicle_id=vehicle_id,
                trip_id=trip_id,
                driver_id=driver_id,
                event_type=SafetyEventType.OUT_OF_HOURS_MOVEMENT,
                severity="MEDIUM",
                title="Potential safety event detected: Out-of-Hours Movement",
                explanation=(
                    f"Potential safety event detected: vehicle moving at {round(speed_kmh, 1)} km/h "
                    f"at {recorded_at.astimezone(tz).strftime('%H:%M')} local time "
                    f"(configured hours: {settings.SAFETY_OPERATING_START_HOUR:02d}:00–{settings.SAFETY_OPERATING_END_HOUR:02d}:00)."
                ),
                lat=lat,
                lng=lng,
                now=recorded_at,
                max_speed=speed_kmh,
            )

    await db.vehicle_safety_state.update_one(
        {"school_id": school_id, "vehicle_id": vehicle_id},
        {
            "$set": {
                "speeding_consecutive_count": speed_count,
                "idle_started_at": idle_started_at,
                "idle_lat": idle_lat,
                "idle_lng": idle_lng,
                "updated_at": recorded_at,
            }
        },
        upsert=True,
    )


async def list_safety_events(
    school_id: str,
    status: Optional[str] = None,
    event_type: Optional[str] = None,
    vehicle_id: Optional[str] = None,
) -> dict:
    db = get_database()
    sid = ObjectId(school_id)
    q: dict = {"school_id": sid}
    if status:
        q["status"] = status
    if event_type:
        q["event_type"] = event_type
    if vehicle_id and ObjectId.is_valid(vehicle_id):
        q["vehicle_id"] = ObjectId(vehicle_id)

    docs = await db.driving_safety_events.find(q).sort("last_observed_at", -1).to_list(200)
    all_school = await db.driving_safety_events.find({"school_id": sid}, {"event_type": 1, "status": 1}).to_list(1000)

    summary = {
        "total": len(all_school),
        "open_or_acknowledged": sum(1 for d in all_school if d.get("status") in ("OPEN", "ACKNOWLEDGED")),
        "resolved": sum(1 for d in all_school if d.get("status") in ("RESOLVED", "DISMISSED")),
        "speeding": sum(1 for d in all_school if d.get("event_type") == SafetyEventType.SPEEDING.value),
        "excessive_idling": sum(1 for d in all_school if d.get("event_type") == SafetyEventType.EXCESSIVE_IDLING.value),
        "out_of_hours": sum(1 for d in all_school if d.get("event_type") == SafetyEventType.OUT_OF_HOURS_MOVEMENT.value),
        "route_deviation": sum(1 for d in all_school if d.get("event_type") == SafetyEventType.ROUTE_DEVIATION.value),
    }
    return {"summary": summary, "items": [_serialize_safety_event(d) for d in docs]}


async def review_safety_event(
    school_id: str,
    event_id: str,
    payload: SafetyEventReviewRequest,
    actor: UserMeOut,
) -> dict:
    if not ObjectId.is_valid(event_id):
        raise BadRequestException("Invalid event_id")
    db = get_database()
    sid = ObjectId(school_id)
    e_oid = ObjectId(event_id)
    existing = await db.driving_safety_events.find_one({"_id": e_oid, "school_id": sid})
    if not existing:
        raise NotFoundException("Safety event not found")

    now = datetime.now(timezone.utc)
    await db.driving_safety_events.update_one(
        {"_id": e_oid},
        {
            "$set": {
                "status": payload.status.value,
                "review_note": payload.review_note,
                "reviewed_by_user_id": ObjectId(actor.id),
                "reviewed_at": now,
                "updated_at": now,
            }
        },
    )
    await record_audit_log(
        action="SAFETY_EVENT_REVIEWED",
        entity_type="driving_safety_event",
        entity_id=event_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"status": payload.status.value, "event_type": existing.get("event_type")},
    )
    updated = await db.driving_safety_events.find_one({"_id": e_oid})
    return _serialize_safety_event(updated)
