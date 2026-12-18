"""
Explicit bootstrap script to create the initial School and School Administrator.
Usage:
    python scripts/bootstrap_admin.py
Reads credentials from environment variables (.env). Never auto-runs on server startup.
"""
import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.core.security import hash_password
from app.database.indexes import ensure_indexes
from app.database.mongodb import close_mongo_connection, connect_to_mongo, get_database
from app.models.enums import AccountStatus, UserRole
from app.services.audit_service import record_audit_log


async def bootstrap() -> None:
    try:
        settings = get_settings()
    except Exception as exc:
        print(f"[ERROR] Configuration error: {exc}")
        sys.exit(1)

    if not settings.ADMIN_EMAIL or not settings.ADMIN_PASSWORD or not settings.ADMIN_NAME:
        print("[ERROR] ADMIN_NAME, ADMIN_EMAIL, and ADMIN_PASSWORD must be set in .env before running bootstrap.")
        sys.exit(1)

    await connect_to_mongo()
    db = get_database()
    await ensure_indexes(db)

    now = datetime.now(timezone.utc)

    # Ensure initial school exists (idempotent)
    school = await db.schools.find_one({"name": settings.SCHOOL_NAME})
    if not school:
        school_doc = {
            "name": settings.SCHOOL_NAME,
            "address": settings.SCHOOL_ADDRESS,
            "contact_number": settings.SCHOOL_CONTACT,
            "transport_contact": settings.SCHOOL_TRANSPORT_CONTACT,
            "location": {"type": "Point", "coordinates": [settings.SCHOOL_LNG, settings.SCHOOL_LAT]},
            "academic_year": "2026-2027",
            "configuration": {
                "working_days": ["MON", "TUE", "WED", "THU", "FRI"],
                "default_geofence_radius_meters": 150,
                "default_gps_source": "HARDWARE",
                "allow_driver_multiple_vehicles": False,
                "expose_driver_contact_to_parents": True,
            },
            "created_at": now,
            "updated_at": now,
        }
        res = await db.schools.insert_one(school_doc)
        school_id = res.inserted_id
        print(f"[OK] Created school '{settings.SCHOOL_NAME}' (id={school_id}).")
    else:
        school_id = school["_id"]
        print(f"[INFO] School '{settings.SCHOOL_NAME}' already exists (id={school_id}).")

    # Prevent duplicate administrator creation
    admin_email = settings.ADMIN_EMAIL.strip().lower()
    existing_admin = await db.users.find_one({"email": admin_email, "role": UserRole.SCHOOL_ADMIN.value})
    if existing_admin:
        print(f"[INFO] Administrator '{admin_email}' already exists. Skipping duplicate creation.")
    else:
        admin_doc = {
            "school_id": school_id,
            "role": UserRole.SCHOOL_ADMIN.value,
            "full_name": settings.ADMIN_NAME.strip(),
            "email": admin_email,
            "mobile_number": None,
            "password_hash": hash_password(settings.ADMIN_PASSWORD),
            "account_status": AccountStatus.ACTIVE.value,
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
        res = await db.users.insert_one(admin_doc)
        await record_audit_log(
            action="INITIAL_ADMIN_BOOTSTRAPPED",
            entity_type="user",
            entity_id=str(res.inserted_id),
            actor_id=str(res.inserted_id),
            actor_role=UserRole.SCHOOL_ADMIN.value,
            school_id=str(school_id),
            metadata={"email": admin_email},
        )
        print(f"[OK] Created initial School Administrator '{admin_email}' (id={res.inserted_id}).")

    await close_mongo_connection()


if __name__ == "__main__":
    asyncio.run(bootstrap())
