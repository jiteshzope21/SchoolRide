from datetime import datetime, timezone
from typing import Optional
from bson import ObjectId
from app.core.config import get_settings
from app.database.mongodb import get_database
from app.models.enums import DeviceHealthStatus, NotificationType
from app.services.notification_service import dispatch_background_notification, notify_school_admins


async def record_device_diagnostic(
    db,
    school_id: ObjectId,
    vehicle_id: Optional[ObjectId],
    device_identifier: Optional[str],
    field: str,
    now: Optional[datetime] = None,
    battery_level: Optional[float] = None,
) -> None:
    """Increment diagnostic counters without exposing credentials."""
    if not vehicle_id and not device_identifier:
        return
    ts = now or datetime.now(timezone.utc)
    q = {"school_id": school_id}
    if vehicle_id:
        q["vehicle_id"] = vehicle_id
    else:
        q["device_identifier"] = device_identifier

    inc_fields = {}
    if field in ("invalid_reading_count", "duplicate_reading_count", "auth_failure_count", "rate_limit_count"):
        inc_fields[field] = 1

    set_fields: dict = {"updated_at": ts}
    if device_identifier:
        set_fields["device_identifier"] = device_identifier
    if field == "accepted":
        set_fields["last_accepted_at"] = ts
        set_fields["last_received_at"] = ts
    elif field in ("invalid_reading_count", "duplicate_reading_count", "received"):
        set_fields["last_received_at"] = ts
    if battery_level is not None:
        set_fields["battery_level"] = float(battery_level)

    update_doc: dict = {"$set": set_fields}
    if inc_fields:
        update_doc["$inc"] = inc_fields

    await db.device_health_stats.update_one(q, update_doc, upsert=True)


def classify_vehicle_health(
    live_loc: Optional[dict],
    device: Optional[dict],
    stats: Optional[dict],
    now: datetime,
) -> tuple[str, str]:
    settings = get_settings()
    if not live_loc and not device:
        return DeviceHealthStatus.UNKNOWN.value, "No GPS device or location history recorded."

    if not live_loc:
        return DeviceHealthStatus.OFFLINE.value, "Device registered but no accepted GPS update received yet."

    rec_at = live_loc.get("recorded_at")
    if not rec_at:
        return DeviceHealthStatus.UNKNOWN.value, "Missing GPS timestamp."
    if rec_at.tzinfo is None:
        rec_at = rec_at.replace(tzinfo=timezone.utc)

    age_seconds = max(0.0, (now - rec_at).total_seconds())
    accuracy = live_loc.get("accuracy")
    source_type = live_loc.get("source_type", "UNKNOWN")

    stale_limit = settings.GPS_STALE_LIVE_SECONDS
    offline_limit = settings.GPS_OFFLINE_THRESHOLD_SECONDS
    if source_type in ("DRIVER_MOBILE",):
        stale_limit = max(stale_limit, settings.GPS_STATIONARY_INTERVAL_SECONDS * 3)

    if age_seconds > offline_limit:
        return DeviceHealthStatus.OFFLINE.value, f"No GPS update for {int(age_seconds // 60)} min."
    if age_seconds > stale_limit:
        return DeviceHealthStatus.STALE.value, f"Last GPS update was {int(age_seconds)}s ago."
    if accuracy is not None and float(accuracy) > settings.GPS_DEGRADED_ACCURACY_METERS:
        return DeviceHealthStatus.DEGRADED.value, f"Poor GPS accuracy ({round(float(accuracy))}m)."
    if stats and (stats.get("invalid_reading_count", 0) > 10 or stats.get("auth_failure_count", 0) > 5):
        return DeviceHealthStatus.DEGRADED.value, "Elevated GPS error or authentication failures."

    return DeviceHealthStatus.HEALTHY.value, "Receiving timely, accurate GPS updates."


async def sync_device_health_alert(
    db,
    school_id: ObjectId,
    vehicle_id: ObjectId,
    health_status: str,
    reason: str,
    now: datetime,
) -> None:
    open_evt = await db.device_health_events.find_one(
        {"school_id": school_id, "vehicle_id": vehicle_id, "status": "OPEN"}
    )
    if health_status in (DeviceHealthStatus.OFFLINE.value, DeviceHealthStatus.DEGRADED.value):
        if not open_evt:
            await db.device_health_events.insert_one(
                {
                    "school_id": school_id,
                    "vehicle_id": vehicle_id,
                    "health_status": health_status,
                    "reason": reason,
                    "status": "OPEN",
                    "opened_at": now,
                    "resolved_at": None,
                }
            )
            dispatch_background_notification(
                notify_school_admins(
                    db,
                    school_id,
                    NotificationType.GPS_UNAVAILABLE,
                    f"GPS Health Alert: {health_status}",
                    f"Vehicle {str(vehicle_id)} GPS health is {health_status}: {reason}",
                    dedup_prefix=f"gps_health:{str(vehicle_id)}:{now.strftime('%Y%m%d%H')}",
                )
            )
    elif health_status == DeviceHealthStatus.HEALTHY.value and open_evt:
        await db.device_health_events.update_one(
            {"_id": open_evt["_id"]},
            {"$set": {"status": "RESOLVED", "resolved_at": now, "resolution_note": "Reliable tracking resumed"}},
        )


async def get_school_gps_health_dashboard(school_id: str) -> dict:
    db = get_database()
    sid = ObjectId(school_id)
    now = datetime.now(timezone.utc)

    vehicles = await db.vehicles.find({"school_id": sid}).sort("registration_number", 1).to_list(300)
    devices = await db.gps_devices.find({"school_id": sid}).to_list(300)
    live_locs = await db.vehicle_live_locations.find({"school_id": sid}).to_list(300)
    stats_docs = await db.device_health_stats.find({"school_id": sid}).to_list(300)
    open_events = await db.device_health_events.find({"school_id": sid, "status": "OPEN"}).sort("opened_at", -1).to_list(200)

    dev_by_v = {d["vehicle_id"]: d for d in devices if d.get("vehicle_id")}
    loc_by_v = {l["vehicle_id"]: l for l in live_locs if l.get("vehicle_id")}
    stats_by_v = {s["vehicle_id"]: s for s in stats_docs if s.get("vehicle_id")}

    items = []
    counts = {s.value: 0 for s in DeviceHealthStatus}

    for v in vehicles:
        vid = v["_id"]
        dev = dev_by_v.get(vid)
        loc = loc_by_v.get(vid)
        st = stats_by_v.get(vid) or {}

        health_status, health_reason = classify_vehicle_health(loc, dev, st, now)
        counts[health_status] = counts.get(health_status, 0) + 1

        # Battery only when actually supplied (never treat missing as 0%)
        battery = st.get("battery_level")
        if battery is None and loc and isinstance(loc.get("metadata"), dict):
            battery = loc["metadata"].get("battery_level")

        invalid_c = int(st.get("invalid_reading_count", 0))
        dup_c = int(st.get("duplicate_reading_count", 0))
        auth_c = int(st.get("auth_failure_count", 0))
        rl_c = int(st.get("rate_limit_count", 0))

        last_accepted = st.get("last_accepted_at") or (loc.get("received_at") if loc else None)
        last_received = st.get("last_received_at") or (dev.get("last_heartbeat_at") if dev else None) or last_accepted

        items.append(
            {
                "vehicle_id": str(vid),
                "registration_number": v.get("registration_number"),
                "operational_status": v.get("operational_status"),
                "device_identifier": (dev or {}).get("device_identifier") or (loc or {}).get("device_identifier"),
                "gps_source": (loc or {}).get("source_type") or v.get("gps_tracking_source") or "UNKNOWN",
                "health_status": health_status,
                "health_reason": health_reason,
                "accuracy_meters": (loc or {}).get("accuracy"),
                "battery_level": battery,
                "last_gps_at": loc["recorded_at"].isoformat() if loc and loc.get("recorded_at") else None,
                "last_accepted_at": last_accepted.isoformat() if hasattr(last_accepted, "isoformat") else last_accepted,
                "last_received_at": last_received.isoformat() if hasattr(last_received, "isoformat") else last_received,
                "failed_update_count": invalid_c + auth_c + rl_c,
                "invalid_reading_count": invalid_c,
                "duplicate_reading_count": dup_c,
                "auth_failure_count": auth_c,
                "rate_limit_count": rl_c,
            }
        )

    return {
        "summary": {
            "total_vehicles": len(vehicles),
            "healthy": counts[DeviceHealthStatus.HEALTHY.value],
            "degraded": counts[DeviceHealthStatus.DEGRADED.value],
            "stale": counts[DeviceHealthStatus.STALE.value],
            "offline": counts[DeviceHealthStatus.OFFLINE.value],
            "unknown": counts[DeviceHealthStatus.UNKNOWN.value],
            "open_incidents": len(open_events),
        },
        "vehicles": items,
        "open_incidents": [
            {
                "id": str(e["_id"]),
                "vehicle_id": str(e["vehicle_id"]),
                "health_status": e["health_status"],
                "reason": e["reason"],
                "opened_at": e["opened_at"].isoformat() if hasattr(e.get("opened_at"), "isoformat") else e.get("opened_at"),
            }
            for e in open_events
        ],
    }
