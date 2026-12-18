import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from app.core.config import get_settings
from app.core.logging import logger
from app.database.mongodb import get_database
from app.models.enums import AccountStatus, NotificationType, UserRole
from app.schemas.auth import UserMeOut
from app.schemas.operations import GenerateTripsRequest
from app.services import emergency_service, operations_service, trip_generation_service
from app.services.notification_service import notify_school_admins

_scheduler_task: Optional[asyncio.Task] = None
_INSTANCE_ID = str(uuid.uuid4())[:8]
LOCK_NAME = "schoolride_global_scheduler_tick"


def _system_actor(school_id: str) -> UserMeOut:
    return UserMeOut(
        id="000000000000000000000000",
        school_id=school_id,
        school_name="System Scheduler",
        role=UserRole.SCHOOL_ADMIN,
        full_name="System Scheduler",
        email="scheduler@schoolride.system",
        mobile_number=None,
        account_status=AccountStatus.ACTIVE,
        must_change_password=False,
    )


async def _acquire_distributed_lock(db, ttl_seconds: int = 50) -> bool:
    now = datetime.now(timezone.utc)
    lease_until = now + timedelta(seconds=ttl_seconds)
    # Try to claim an expired or non-existent lock atomically
    res = await db.scheduler_locks.find_one_and_update(
        {"lock_name": LOCK_NAME, "lease_until": {"$lte": now}},
        {"$set": {"owner_id": _INSTANCE_ID, "lease_until": lease_until, "acquired_at": now}},
        return_document=True,
    )
    if res:
        return True
    try:
        await db.scheduler_locks.insert_one(
            {"lock_name": LOCK_NAME, "owner_id": _INSTANCE_ID, "lease_until": lease_until, "acquired_at": now}
        )
        return True
    except DuplicateKeyError:
        return False


async def _renew_distributed_lock(db, ttl_seconds: int = 50) -> None:
    now = datetime.now(timezone.utc)
    await db.scheduler_locks.update_one(
        {"lock_name": LOCK_NAME, "owner_id": _INSTANCE_ID},
        {"$set": {"lease_until": now + timedelta(seconds=ttl_seconds)}},
    )


async def _release_distributed_lock(db) -> None:
    await db.scheduler_locks.update_one(
        {"lock_name": LOCK_NAME, "owner_id": _INSTANCE_ID},
        {"$set": {"lease_until": datetime.now(timezone.utc)}},
    )


async def run_scheduler_tick_once(bypass_lock: bool = False) -> dict:
    """Execute one idempotent maintenance cycle across all schools with distributed lock."""
    settings = get_settings()
    db = get_database()
    if not bypass_lock:
        acquired = await _acquire_distributed_lock(db, ttl_seconds=max(30, settings.SCHEDULER_INTERVAL_SECONDS - 5))
        if not acquired:
            return {"skipped_lock": True, "schools": 0, "escalated": 0, "trips_created": 0, "compliance_alerts": 0}

    started_at = datetime.now(timezone.utc)
    today_date = started_at.date()
    today_str = today_date.isoformat()
    summary = {
        "skipped_lock": False,
        "schools": 0,
        "escalated": 0,
        "trips_created": 0,
        "compliance_alerts": 0,
        "owner_id": _INSTANCE_ID,
    }

    try:
        schools = await db.schools.find({}, {"_id": 1, "configuration": 1}).to_list(length=500)
        for sc in schools:
            sid_str = str(sc["_id"])
            sid_oid = sc["_id"]
            cfg = sc.get("configuration") or {}
            summary["schools"] += 1
            actor = _system_actor(sid_str)
            if not bypass_lock:
                await _renew_distributed_lock(db, ttl_seconds=max(30, settings.SCHEDULER_INTERVAL_SECONDS - 5))

            try:
                school_tz = ZoneInfo(cfg.get("timezone") or "UTC")
            except Exception:
                school_tz = timezone.utc
            school_today = datetime.now(school_tz).date()

            # 1. Autonomous emergency escalation
            try:
                esc = await emergency_service.check_and_escalate_emergencies(
                    sid_str, threshold_minutes=settings.EMERGENCY_ESCALATION_MINUTES
                )
                summary["escalated"] += esc
            except Exception as exc:
                logger.warning("Scheduler escalation check failed for school %s: %s", sid_str, exc)

            # 2. Assignment-driven recurring trip generation (today + lookahead, recovers missed runs)
            if cfg.get("auto_trip_generation_enabled", True):
                for offset in range(max(1, settings.RECURRING_TRIP_LOOKAHEAD_DAYS)):
                    target_str = (school_today + timedelta(days=offset)).isoformat()
                    try:
                        gen_a = await trip_generation_service.generate_trips_from_assignments(
                            sid_str, target_str, actor
                        )
                        summary["trips_created"] += gen_a.get("created_count", 0)
                    except Exception as exc:
                        logger.warning("Scheduler assignment generation failed for %s on %s: %s", sid_str, target_str, exc)

            # 3. Route-level recurring schedules (backward compatibility)
            try:
                gen = await operations_service.generate_trips_from_schedules(
                    sid_str,
                    GenerateTripsRequest(days_ahead=settings.RECURRING_TRIP_LOOKAHEAD_DAYS),
                    actor,
                )
                summary["trips_created"] += gen.get("created_count", 0)
            except Exception as exc:
                logger.warning("Scheduler recurring trip generation failed for school %s: %s", sid_str, exc)

            # 4. Deduplicated compliance expiry alerts
            try:
                alerts = await operations_service.get_compliance_alerts(sid_str)
                for doc in alerts.get("expiring_vehicle_documents", []):
                    await notify_school_admins(
                        db,
                        sid_oid,
                        NotificationType.BUS_DELAYED,
                        f"Vehicle Document {doc['status']}: {doc.get('vehicle_registration') or doc['vehicle_id']}",
                        f"{doc['doc_type']} (#{doc['document_number']}) expires on {doc['expiry_date']}.",
                        dedup_prefix=f"veh_doc_alert:{doc['id']}:{today_str}",
                    )
                    summary["compliance_alerts"] += 1
                for lic in alerts.get("expiring_driver_licenses", []):
                    await notify_school_admins(
                        db,
                        sid_oid,
                        NotificationType.BUS_DELAYED,
                        f"Driver License {lic['status']}: {lic.get('full_name')}",
                        f"License #{lic['license_number']} expires on {lic['expiry_date']}.",
                        dedup_prefix=f"drv_lic_alert:{lic['driver_id']}:{today_str}",
                    )
                    summary["compliance_alerts"] += 1
            except Exception as exc:
                logger.warning("Scheduler compliance check failed for school %s: %s", sid_str, exc)

        finished_at = datetime.now(timezone.utc)
        await db.scheduler_runs.insert_one(
            {
                "owner_id": _INSTANCE_ID,
                "started_at": started_at,
                "finished_at": finished_at,
                "status": "SUCCESS",
                "summary": summary,
            }
        )
    finally:
        if not bypass_lock:
            await _release_distributed_lock(db)

    return summary


async def get_scheduler_status() -> dict:
    db = get_database()
    settings = get_settings()
    last_run = await db.scheduler_runs.find_one({}, sort=[("started_at", -1)])
    lock = await db.scheduler_locks.find_one({"lock_name": LOCK_NAME})
    return {
        "enabled": settings.SCHEDULER_ENABLED,
        "interval_seconds": settings.SCHEDULER_INTERVAL_SECONDS,
        "instance_id": _INSTANCE_ID,
        "running": _scheduler_task is not None and not _scheduler_task.done(),
        "last_run": {
            "started_at": last_run["started_at"].isoformat() if last_run and last_run.get("started_at") else None,
            "finished_at": last_run["finished_at"].isoformat() if last_run and last_run.get("finished_at") else None,
            "status": last_run.get("status") if last_run else None,
            "summary": last_run.get("summary") if last_run else None,
        }
        if last_run
        else None,
        "lock_owner": lock.get("owner_id") if lock else None,
    }


async def _scheduler_loop() -> None:
    settings = get_settings()
    interval = max(15, settings.SCHEDULER_INTERVAL_SECONDS)
    logger.info("Autonomous background scheduler started (interval=%ss, instance=%s).", interval, _INSTANCE_ID)
    try:
        while True:
            try:
                await run_scheduler_tick_once()
            except Exception as exc:
                logger.error("Scheduler tick error: %s", exc)
            await asyncio.sleep(interval)
    except asyncio.CancelledError:
        logger.info("Autonomous background scheduler stopped cleanly.")
        raise


def start_scheduler() -> None:
    global _scheduler_task
    settings = get_settings()
    if not settings.SCHEDULER_ENABLED:
        logger.info("Autonomous background scheduler is disabled (SCHEDULER_ENABLED=false).")
        return
    if _scheduler_task is None or _scheduler_task.done():
        _scheduler_task = asyncio.create_task(_scheduler_loop())


async def stop_scheduler() -> None:
    global _scheduler_task
    if _scheduler_task is not None and not _scheduler_task.done():
        _scheduler_task.cancel()
        try:
            await _scheduler_task
        except asyncio.CancelledError:
            pass
    _scheduler_task = None
