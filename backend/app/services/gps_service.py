import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from app.core.config import get_settings
from app.core.exceptions import (
    BadRequestException,
    ConflictException,
    ForbiddenException,
    NotFoundException,
    TooManyRequestsException,
    UnauthorizedException,
)
from app.database.mongodb import get_database
from app.integrations.cache.redis_client import cache_service
from app.models.enums import GPSSourceType, OperationalStatus, TripStatus, UserRole
from app.schemas.auth import UserMeOut
from app.schemas.gps import (
    GPSDeviceOut,
    GPSDeviceRegisterRequest,
    HardwareGPSPayloadIn,
    LiveVehicleLocationOut,
    NormalizedGPSEventIn,
)
from app.services.audit_service import record_audit_log
from app.services.deviation_service import evaluate_route_deviation
from app.services.eta_service import compute_trip_eta
from app.services.geofence_service import evaluate_geofences
from app.services.gps_health_service import classify_vehicle_health, record_device_diagnostic, sync_device_health_alert
from app.services.safety_service import evaluate_driving_safety
from app.services.trip_service import ACTIVE_TRIP_STATUSES
from app.services.websocket_manager import ws_manager


def _hash_device_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


async def register_gps_device(school_id: str, payload: GPSDeviceRegisterRequest, actor: UserMeOut) -> GPSDeviceOut:
    if not ObjectId.is_valid(payload.vehicle_id):
        raise BadRequestException("Invalid vehicle_id")
    db = get_database()
    sid = ObjectId(school_id)
    v_oid = ObjectId(payload.vehicle_id)

    vehicle = await db.vehicles.find_one({"_id": v_oid, "school_id": sid})
    if not vehicle:
        raise NotFoundException("Vehicle not found in this school")

    raw_key = f"sr_dev_{secrets.token_urlsafe(24)}"
    now = datetime.now(timezone.utc)
    doc = {
        "school_id": sid,
        "vehicle_id": v_oid,
        "device_identifier": payload.device_identifier.strip(),
        "manufacturer": payload.manufacturer,
        "model": payload.model,
        "protocol": payload.protocol,
        "api_key_hash": _hash_device_key(raw_key),
        "status": "ACTIVE",
        "last_heartbeat_at": None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = await db.gps_devices.insert_one(doc)
    except DuplicateKeyError:
        raise ConflictException(f"Device identifier '{payload.device_identifier}' is already registered")

    await db.vehicles.update_one({"_id": v_oid}, {"$set": {"gps_device_id": res.inserted_id, "updated_at": now}})
    await record_audit_log(
        action="GPS_DEVICE_REGISTERED",
        entity_type="gps_device",
        entity_id=str(res.inserted_id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"device_identifier": doc["device_identifier"], "vehicle_id": payload.vehicle_id},
    )
    return GPSDeviceOut(
        id=str(res.inserted_id),
        school_id=school_id,
        vehicle_id=payload.vehicle_id,
        device_identifier=doc["device_identifier"],
        manufacturer=doc["manufacturer"],
        model=doc["model"],
        protocol=doc["protocol"],
        status=doc["status"],
        api_key_plaintext=raw_key,
    )


async def set_gps_device_status(school_id: str, device_id: str, status: str, actor: UserMeOut) -> GPSDeviceOut:
    if not ObjectId.is_valid(device_id):
        raise BadRequestException("Invalid device_id")
    if status not in ("ACTIVE", "INACTIVE"):
        raise BadRequestException("Status must be ACTIVE or INACTIVE")
    db = get_database()
    sid = ObjectId(school_id)
    d_oid = ObjectId(device_id)
    existing = await db.gps_devices.find_one({"_id": d_oid, "school_id": sid})
    if not existing:
        raise NotFoundException("GPS device not found")

    await db.gps_devices.update_one(
        {"_id": d_oid},
        {"$set": {"status": status, "updated_at": datetime.now(timezone.utc)}},
    )
    await record_audit_log(
        action=f"GPS_DEVICE_{status}",
        entity_type="gps_device",
        entity_id=device_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
    )
    updated = await db.gps_devices.find_one({"_id": d_oid})
    return GPSDeviceOut(
        id=str(updated["_id"]),
        school_id=school_id,
        vehicle_id=str(updated["vehicle_id"]),
        device_identifier=updated["device_identifier"],
        manufacturer=updated.get("manufacturer"),
        model=updated.get("model"),
        protocol=updated.get("protocol", "HTTPS_JSON"),
        status=updated["status"],
        last_heartbeat_at=updated.get("last_heartbeat_at"),
    )


async def list_gps_devices(school_id: str) -> list[GPSDeviceOut]:
    db = get_database()
    docs = await db.gps_devices.find({"school_id": ObjectId(school_id)}).sort("created_at", -1).to_list(200)
    return [
        GPSDeviceOut(
            id=str(d["_id"]),
            school_id=str(d["school_id"]),
            vehicle_id=str(d["vehicle_id"]),
            device_identifier=d["device_identifier"],
            manufacturer=d.get("manufacturer"),
            model=d.get("model"),
            protocol=d.get("protocol", "HTTPS_JSON"),
            status=d.get("status", "ACTIVE"),
            last_heartbeat_at=d.get("last_heartbeat_at"),
        )
        for d in docs
    ]


async def ingest_authenticated_gps(
    payload: NormalizedGPSEventIn,
    actor: UserMeOut,
    client_ip: str,
) -> LiveVehicleLocationOut:
    settings = get_settings()
    db = get_database()
    sid = ObjectId(actor.school_id)

    rl_key = f"rl:gps:user:{actor.id}"
    if not await cache_service.check_rate_limit(rl_key, max_attempts=120, window_seconds=60):
        raise TooManyRequestsException("GPS rate limit exceeded")

    if payload.source_type == GPSSourceType.SIMULATED:
        if not settings.SIMULATED_GPS_ENABLED:
            raise ForbiddenException("Simulated GPS ingestion is disabled in this environment")
        if actor.role not in (UserRole.SCHOOL_ADMIN, UserRole.DRIVER):
            raise ForbiddenException("Unauthorized role for simulated GPS")
    elif payload.source_type == GPSSourceType.DRIVER_MOBILE:
        if actor.role != UserRole.DRIVER:
            raise ForbiddenException("Only drivers can submit DRIVER_MOBILE GPS updates")
    else:
        raise BadRequestException("Use /gps/hardware/ingest with X-Device-Key for hardware GPS devices")

    driver_oid = None
    if actor.role == UserRole.DRIVER:
        driver = await db.drivers.find_one({"user_id": ObjectId(actor.id), "school_id": sid})
        if not driver:
            raise NotFoundException("Driver profile not found")
        driver_oid = driver["_id"]
        if not driver.get("assigned_vehicle_id"):
            raise ForbiddenException("Driver has no assigned vehicle")
        if payload.vehicle_id and payload.vehicle_id != str(driver["assigned_vehicle_id"]):
            raise ForbiddenException("Cannot submit GPS for an unassigned vehicle")
        v_oid = driver["assigned_vehicle_id"]
    else:
        if not payload.vehicle_id or not ObjectId.is_valid(payload.vehicle_id):
            raise BadRequestException("Valid vehicle_id is required")
        v_oid = ObjectId(payload.vehicle_id)

    vehicle = await db.vehicles.find_one({"_id": v_oid, "school_id": sid})
    if not vehicle:
        raise NotFoundException("Vehicle not found in this school")
    if vehicle.get("operational_status") != OperationalStatus.ACTIVE.value:
        raise BadRequestException("Vehicle is inactive or under maintenance")

    return await _process_normalized_gps(
        db=db,
        sid=sid,
        v_oid=v_oid,
        driver_oid=driver_oid,
        payload=payload,
        device_identifier=payload.device_identifier or f"mobile:{actor.id}",
    )


async def ingest_hardware_gps(
    payload: HardwareGPSPayloadIn,
    device_key: Optional[str],
    client_ip: str,
) -> LiveVehicleLocationOut:
    if not device_key:
        raise UnauthorizedException("Missing X-Device-Key header")

    rl_key = f"rl:gps:hw:{payload.device_identifier}:{client_ip}"
    if not await cache_service.check_rate_limit(rl_key, max_attempts=120, window_seconds=60):
        raise TooManyRequestsException("Hardware GPS rate limit exceeded")

    db = get_database()
    device = await db.gps_devices.find_one({"device_identifier": payload.device_identifier.strip()})
    if not device:
        raise UnauthorizedException("Unregistered GPS device")
    if device.get("status") != "ACTIVE":
        raise ForbiddenException("GPS device is inactive or deactivated")
    if not device.get("api_key_hash") or device["api_key_hash"] != _hash_device_key(device_key):
        await record_device_diagnostic(
            db, device["school_id"], device["vehicle_id"], device["device_identifier"], "auth_failure_count"
        )
        await record_audit_log(
            action="GPS_DEVICE_AUTH_FAILED",
            entity_type="gps_device",
            entity_id=str(device["_id"]),
            school_id=str(device["school_id"]),
            metadata={"device_identifier": payload.device_identifier, "ip": client_ip},
        )
        raise UnauthorizedException("Invalid GPS device key")

    now = datetime.now(timezone.utc)
    await db.gps_devices.update_one({"_id": device["_id"]}, {"$set": {"last_heartbeat_at": now}})

    normalized = NormalizedGPSEventIn(
        vehicle_id=str(device["vehicle_id"]),
        device_identifier=device["device_identifier"],
        latitude=payload.latitude,
        longitude=payload.longitude,
        speed=payload.speed,
        heading=payload.heading,
        accuracy=payload.accuracy,
        recorded_at=payload.recorded_at,
        source_type=GPSSourceType.HARDWARE_DEVICE,
        metadata=payload.metadata,
    )
    return await _process_normalized_gps(
        db=db,
        sid=device["school_id"],
        v_oid=device["vehicle_id"],
        driver_oid=None,
        payload=normalized,
        device_identifier=device["device_identifier"],
    )


async def _process_normalized_gps(
    db,
    sid: ObjectId,
    v_oid: ObjectId,
    driver_oid: Optional[ObjectId],
    payload: NormalizedGPSEventIn,
    device_identifier: str,
) -> LiveVehicleLocationOut:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    rec_at = payload.recorded_at if payload.recorded_at.tzinfo else payload.recorded_at.replace(tzinfo=timezone.utc)
    # Normalize to MongoDB millisecond precision to ensure exact duplicate timestamp detection
    rec_at = rec_at.replace(microsecond=(rec_at.microsecond // 1000) * 1000)

    # Timestamp freshness & clock-skew protection
    if rec_at > now + timedelta(seconds=60):
        await record_device_diagnostic(db, sid, v_oid, device_identifier, "invalid_reading_count", now=now)
        raise BadRequestException("GPS timestamp is too far in the future")
    if (now - rec_at).total_seconds() > settings.GPS_MAX_AGE_SECONDS:
        await record_device_diagnostic(db, sid, v_oid, device_identifier, "invalid_reading_count", now=now)
        raise BadRequestException("GPS event is stale and exceeds maximum allowed age")

    # Resolve active trip for this vehicle
    trip = await db.trips.find_one(
        {"school_id": sid, "vehicle_id": v_oid, "status": {"$in": ACTIVE_TRIP_STATUSES}}
    )
    if payload.source_type == GPSSourceType.DRIVER_MOBILE and not trip:
        raise ConflictException("No active trip in progress for this vehicle")
    if payload.trip_id and trip and str(trip["_id"]) != payload.trip_id:
        raise BadRequestException("Provided trip_id does not match the vehicle's active trip")

    trip_id_str = str(trip["_id"]) if trip else None
    effective_driver_id = str(driver_oid or (trip["driver_id"] if trip else "")) or None

    live_doc = {
        "school_id": sid,
        "vehicle_id": v_oid,
        "trip_id": trip["_id"] if trip else None,
        "driver_id": ObjectId(effective_driver_id) if effective_driver_id else None,
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "location": {"type": "Point", "coordinates": [payload.longitude, payload.latitude]},
        "speed": payload.speed,
        "heading": payload.heading,
        "accuracy": payload.accuracy,
        "source_type": payload.source_type.value,
        "device_identifier": device_identifier,
        "recorded_at": rec_at,
        "received_at": now,
        "is_simulated": payload.source_type == GPSSourceType.SIMULATED,
    }

    # Atomic duplicate / out-of-order protection against latest live location
    existing_live = await db.vehicle_live_locations.find_one({"school_id": sid, "vehicle_id": v_oid}, {"_id": 1})
    if existing_live:
        upd_res = await db.vehicle_live_locations.update_one(
            {
                "school_id": sid,
                "vehicle_id": v_oid,
                "$or": [
                    {"recorded_at": {"$lt": rec_at}},
                    {"source_type": {"$ne": payload.source_type.value}},
                ],
            },
            {"$set": live_doc},
        )
        if upd_res.matched_count == 0:
            await record_device_diagnostic(db, sid, v_oid, device_identifier, "duplicate_reading_count", now=now)
            raise ConflictException("Duplicate or out-of-order GPS timestamp")
    else:
        try:
            await db.vehicle_live_locations.insert_one(live_doc)
        except DuplicateKeyError:
            raise ConflictException("Concurrent GPS update conflict; retry with newer timestamp")

    # Sample into gps_events to protect MongoDB Atlas storage
    last_event = await db.gps_events.find_one(
        {"school_id": sid, "vehicle_id": v_oid},
        sort=[("recorded_at", -1)],
    )
    should_sample = True
    if last_event and last_event.get("recorded_at"):
        last_rec = last_event["recorded_at"]
        if last_rec.tzinfo is None:
            last_rec = last_rec.replace(tzinfo=timezone.utc)
        if (rec_at - last_rec).total_seconds() < settings.GPS_HISTORY_SAMPLE_SECONDS:
            should_sample = False

    if should_sample:
        await db.gps_events.insert_one(
            {
                "school_id": sid,
                "vehicle_id": v_oid,
                "trip_id": trip["_id"] if trip else None,
                "driver_id": live_doc["driver_id"],
                "location": live_doc["location"],
                "latitude": payload.latitude,
                "longitude": payload.longitude,
                "speed": payload.speed,
                "heading": payload.heading,
                "accuracy": payload.accuracy,
                "source_type": payload.source_type.value,
                "device_identifier": device_identifier,
                "recorded_at": rec_at,
                "received_at": now,
                "is_simulated": live_doc["is_simulated"],
            }
        )

    out = LiveVehicleLocationOut(
        vehicle_id=str(v_oid),
        school_id=str(sid),
        trip_id=trip_id_str,
        driver_id=effective_driver_id,
        latitude=payload.latitude,
        longitude=payload.longitude,
        speed=payload.speed,
        heading=payload.heading,
        accuracy=payload.accuracy,
        source_type=payload.source_type,
        device_identifier=device_identifier,
        recorded_at=rec_at,
        received_at=now,
        is_stale=False,
        is_simulated=live_doc["is_simulated"],
    )

    await cache_service.set_json(
        f"school:{str(sid)}:vehicle:{str(v_oid)}:location",
        out.model_dump(mode="json"),
        ttl_seconds=max(120, settings.GPS_STALE_LIVE_SECONDS * 2),
    )

    battery_val = None
    if isinstance(payload.metadata, dict) and payload.metadata.get("battery_level") is not None:
        try:
            battery_val = float(payload.metadata["battery_level"])
        except (TypeError, ValueError):
            battery_val = None
    await record_device_diagnostic(db, sid, v_oid, device_identifier, "accepted", now=now, battery_level=battery_val)
    h_status, h_reason = classify_vehicle_health(live_doc, None, None, now)
    await sync_device_health_alert(db, sid, v_oid, h_status, h_reason, now)

    # Active trip intelligence: geofencing, deviation, safety, ETA
    eta_out = None
    deviation_status = None
    await evaluate_driving_safety(
        db=db,
        school_id=sid,
        vehicle_id=v_oid,
        trip=trip,
        driver_id=live_doc["driver_id"],
        lat=payload.latitude,
        lng=payload.longitude,
        speed_kmh=payload.speed,
        accuracy=payload.accuracy,
        recorded_at=rec_at,
    )
    if trip and trip["status"] == TripStatus.IN_PROGRESS.value:
        await evaluate_geofences(db, trip, payload.latitude, payload.longitude, payload.accuracy)
        dev = await evaluate_route_deviation(db, trip, payload.latitude, payload.longitude, payload.accuracy)
        deviation_status = dev.value
        refreshed_trip = await db.trips.find_one({"_id": trip["_id"]})
        eta_out = await compute_trip_eta(db, refreshed_trip, live_doc)

    await ws_manager.broadcast_vehicle_update(
        school_id=str(sid),
        vehicle_id=str(v_oid),
        payload={
            "type": "VEHICLE_LOCATION_UPDATE",
            "vehicle_id": str(v_oid),
            "location": out.model_dump(mode="json"),
            "deviation_status": deviation_status,
            "eta": eta_out.model_dump(mode="json") if eta_out else None,
        },
    )
    return out


async def get_latest_vehicle_location(school_id: str, vehicle_id: str) -> Optional[LiveVehicleLocationOut]:
    if not ObjectId.is_valid(vehicle_id):
        raise BadRequestException("Invalid vehicle_id")
    settings = get_settings()
    now = datetime.now(timezone.utc)

    cached = await cache_service.get_json(f"school:{school_id}:vehicle:{vehicle_id}:location")
    if cached:
        loc = LiveVehicleLocationOut(**cached)
        rec = loc.recorded_at if loc.recorded_at.tzinfo else loc.recorded_at.replace(tzinfo=timezone.utc)
        loc.is_stale = (now - rec).total_seconds() > settings.GPS_STALE_LIVE_SECONDS
        return loc

    db = get_database()
    doc = await db.vehicle_live_locations.find_one(
        {"school_id": ObjectId(school_id), "vehicle_id": ObjectId(vehicle_id)}
    )
    if not doc:
        return None
    rec = doc["recorded_at"] if doc["recorded_at"].tzinfo else doc["recorded_at"].replace(tzinfo=timezone.utc)
    return LiveVehicleLocationOut(
        vehicle_id=str(doc["vehicle_id"]),
        school_id=str(doc["school_id"]),
        trip_id=str(doc["trip_id"]) if doc.get("trip_id") else None,
        driver_id=str(doc["driver_id"]) if doc.get("driver_id") else None,
        latitude=doc["latitude"],
        longitude=doc["longitude"],
        speed=doc.get("speed", 0.0),
        heading=doc.get("heading"),
        accuracy=doc.get("accuracy"),
        source_type=GPSSourceType(doc["source_type"]),
        device_identifier=doc.get("device_identifier"),
        recorded_at=rec,
        received_at=doc["received_at"],
        is_stale=(now - rec).total_seconds() > settings.GPS_STALE_LIVE_SECONDS,
        is_simulated=bool(doc.get("is_simulated", False)),
    )
