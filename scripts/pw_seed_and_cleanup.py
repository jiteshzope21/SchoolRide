"""
Playwright UI Test Fixture Seeder & Cleanup Utility.
Reads ADMIN_EMAIL / ADMIN_PASSWORD from .env (never hardcoded), creates isolated
temporary test records prefixed with 'pw_<run_id>', and cleans up ONLY its own
temporary records on cleanup.

Usage:
    backend\.venv\Scripts\python.exe scripts\pw_seed_and_cleanup.py seed <state_file>
    backend\.venv\Scripts\python.exe scripts\pw_seed_and_cleanup.py cleanup <state_file>
"""
import asyncio
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from bson import ObjectId

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.core.security import hash_password
from app.database.mongodb import close_mongo_connection, connect_to_mongo, get_database
from app.models.enums import AccountStatus, NotificationType, UserRole
from app.services.notification_service import create_notification


async def _login_and_activate(client: httpx.AsyncClient, role: str, identifier: str, pw: str, new_pw: str) -> tuple[str, str]:
    r = await client.post("/api/v1/auth/login", json={"role": role, "identifier": identifier, "password": pw})
    r.raise_for_status()
    tok = r.json()["access_token"]
    uid = r.json()["user"]["id"]
    if r.json()["user"].get("must_change_password"):
        await client.post(
            "/api/v1/auth/change-password",
            headers={"Authorization": f"Bearer {tok}"},
            json={"current_password": pw, "new_password": new_pw},
        )
        r2 = await client.post("/api/v1/auth/login", json={"role": role, "identifier": identifier, "password": new_pw})
        r2.raise_for_status()
        tok = r2.json()["access_token"]
    return tok, uid


async def seed(state_file: str) -> None:
    settings = get_settings()
    base_url = "http://localhost:8000"
    run_id = uuid.uuid4().hex[:8]
    created: dict[str, list[str]] = {
        "students": [],
        "parents": [],
        "drivers": [],
        "vehicles": [],
        "routes": [],
        "allocations": [],
        "gps_devices": [],
        "trips": [],
        "emergencies": [],
        "users": [],
    }

    # Create a dedicated temporary School Admin account for Playwright UI tests
    await connect_to_mongo()
    db = get_database()
    school_doc = await db.schools.find_one({}, {"_id": 1})
    if not school_doc:
        raise RuntimeError("No school found in database. Run scripts/bootstrap_admin.py first.")
    pw_admin_email = f"pw_admin_{run_id}@e2e.local"
    pw_admin_pw = f"PwAdm!{run_id}"
    now = datetime.now(timezone.utc)
    adm_insert = await db.users.insert_one(
        {
            "school_id": school_doc["_id"],
            "role": UserRole.SCHOOL_ADMIN.value,
            "full_name": f"PW Admin {run_id}",
            "email": pw_admin_email,
            "mobile_number": None,
            "password_hash": hash_password(pw_admin_pw),
            "account_status": AccountStatus.ACTIVE.value,
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )
    created["users"].append(str(adm_insert.inserted_id))
    await close_mongo_connection()

    async with httpx.AsyncClient(base_url=base_url, timeout=15.0) as client:
        adm_r = await client.post(
            "/api/v1/auth/login",
            json={"role": "SCHOOL_ADMIN", "identifier": pw_admin_email, "password": pw_admin_pw},
        )
        adm_r.raise_for_status()
        adm_tok = adm_r.json()["access_token"]
        adm_uid = adm_r.json()["user"]["id"]
        adm_h = {"Authorization": f"Bearer {adm_tok}"}

        # 3 students: st1 & st2 linked to Parent 1, st3 linked to Parent 2 (unrelated)
        st1 = (await client.post("/api/v1/students", headers=adm_h, json={"admission_number": f"PW1-{run_id}", "full_name": f"PW Child1 {run_id}", "class_name": "5", "division": "A", "residential_address": "100 PW Lane"})).json()["id"]
        st2 = (await client.post("/api/v1/students", headers=adm_h, json={"admission_number": f"PW2-{run_id}", "full_name": f"PW Child2 {run_id}", "class_name": "3", "division": "B", "residential_address": "100 PW Lane"})).json()["id"]
        st3 = (await client.post("/api/v1/students", headers=adm_h, json={"admission_number": f"PW3-{run_id}", "full_name": f"PW Unrelated {run_id}", "class_name": "6", "division": "C", "residential_address": "200 Other Rd"})).json()["id"]
        created["students"].extend([st1, st2, st3])

        p1_mob = f"+9191{int(run_id, 16) % 100000000:08d}"
        p1_pw = f"PwPar1!{run_id}"
        p1_id = (await client.post("/api/v1/parents", headers=adm_h, json={"full_name": f"PW Parent1 {run_id}", "mobile_number": p1_mob, "initial_password": f"Init{p1_pw}", "linked_student_ids": [st1, st2]})).json()["id"]
        created["parents"].append(p1_id)
        _, p1_uid = await _login_and_activate(client, "PARENT", p1_mob, f"Init{p1_pw}", p1_pw)

        d1_mob = f"+9190{int(run_id, 16) % 100000000:08d}"
        d1_pw = f"PwDrv1!{run_id}"
        d1_id = (await client.post("/api/v1/drivers", headers=adm_h, json={"full_name": f"PW Driver {run_id}", "mobile_number": d1_mob, "emergency_contact": "+919000000000", "license_number": f"PWLIC-{run_id}", "license_expiry": "2030-12-31", "initial_password": f"Init{d1_pw}"})).json()["id"]
        created["drivers"].append(d1_id)
        d1_tok, _ = await _login_and_activate(client, "DRIVER", d1_mob, f"Init{d1_pw}", d1_pw)
        d1_h = {"Authorization": f"Bearer {d1_tok}"}

        v1_id = (await client.post("/api/v1/vehicles", headers=adm_h, json={"registration_number": f"PW-{run_id[:6].upper()}", "vehicle_type": "BUS", "capacity": 15, "gps_tracking_source": "HARDWARE_DEVICE"})).json()["id"]
        created["vehicles"].append(v1_id)
        await client.post(f"/api/v1/vehicles/{v1_id}/assign-driver", headers=adm_h, json={"driver_id": d1_id})

        mr_id = (await client.post("/api/v1/routes", headers=adm_h, json={"route_name": f"PW Route {run_id}", "route_type": "MORNING_PICKUP", "starting_location_name": "PW Depot", "starting_location": {"lat": 28.60, "lng": 77.20}, "assigned_vehicle_id": v1_id, "assigned_driver_id": d1_id})).json()["id"]
        created["routes"].append(mr_id)
        s1_stop = (await client.post(f"/api/v1/routes/{mr_id}/stops", headers=adm_h, json={"stop_name": "PW Stop 1", "address": "100 PW Lane", "location": {"lat": 28.61, "lng": 77.21}})).json()["stops"][0]["id"]
        s2_stop = (await client.post(f"/api/v1/routes/{mr_id}/stops", headers=adm_h, json={"stop_name": "PW Stop 2", "address": "150 PW Ave", "location": {"lat": 28.615, "lng": 77.215}})).json()["stops"][1]["id"]

        for sid in (st1, st2):
            al_id = (await client.post("/api/v1/allocations", headers=adm_h, json={"student_id": sid, "vehicle_id": v1_id, "morning_route_id": mr_id, "morning_stop_id": s1_stop, "afternoon_route_id": mr_id, "afternoon_stop_id": s2_stop})).json()["id"]
            created["allocations"].append(al_id)

        dev = (await client.post("/api/v1/gps/devices", headers=adm_h, json={"vehicle_id": v1_id, "device_identifier": f"IMEI-PW-{run_id}"})).json()
        created["gps_devices"].append(dev["id"])

        today_str = datetime.now(timezone.utc).date().isoformat()
        t_id = (await client.post("/api/v1/trips", headers=adm_h, json={"vehicle_id": v1_id, "driver_id": d1_id, "route_id": mr_id, "trip_type": "MORNING_PICKUP", "scheduled_date": today_str, "scheduled_start_time": "07:30", "mark_ready": True})).json()["id"]
        created["trips"].append(t_id)

        # Start trip and send a live GPS update so Parent & Live Fleet see active trip + GPS + ETA
        await client.post(f"/api/v1/trips/{t_id}/start", headers=d1_h)
        await client.post(
            "/api/v1/gps/hardware/ingest",
            headers={"X-Device-Key": dev["api_key_plaintext"]},
            json={
                "device_identifier": dev["device_identifier"],
                "latitude": 28.605,
                "longitude": 77.205,
                "speed": 22.0,
                "accuracy": 8.0,
                "recorded_at": (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat(),
            },
        )
        # Seed a test SOS incident so admin-emergencies UI test is independent of test order
        sos_res = await client.post(
            "/api/v1/emergencies/sos",
            headers=d1_h,
            json={"trip_id": t_id, "category": "BREAKDOWN", "description": f"PW Seeded SOS {run_id}"},
        )
        if sos_res.status_code == 201:
            created["emergencies"].append(sos_res.json()["id"])

    # Seed one unread notification for Admin as well so Notification UI has an item
    await connect_to_mongo()
    db = get_database()
    if created["emergencies"]:
        await db.emergency_events.update_one(
            {"_id": ObjectId(created["emergencies"][0])},
            {"$set": {"created_at": datetime.now(timezone.utc) - timedelta(seconds=120)}},
        )
    adm_doc = await db.users.find_one({"_id": ObjectId(adm_uid)}, {"school_id": 1})
    if adm_doc:
        await create_notification(
            db, adm_doc["school_id"], ObjectId(adm_uid), NotificationType.BUS_DELAYED,
            f"PW Alert {run_id}", "Test notification for Playwright UI", trip_id=ObjectId(t_id),
            dedup_key=f"pw:notif:{run_id}:adm",
        )
        await create_notification(
            db, adm_doc["school_id"], ObjectId(p1_uid), NotificationType.BUS_APPROACHING,
            f"PW Bus Approaching {run_id}", "Test parent notification for Playwright UI", trip_id=ObjectId(t_id),
            dedup_key=f"pw:notif:{run_id}:par",
        )
    await close_mongo_connection()

    state = {
        "run_id": run_id,
        "admin": {"email": pw_admin_email, "password": pw_admin_pw},
        "parent": {"mobile": p1_mob, "password": p1_pw, "child1_name": f"PW Child1 {run_id}", "child2_name": f"PW Child2 {run_id}", "unrelated_student_id": st3},
        "driver": {"mobile": d1_mob, "password": d1_pw, "name": f"PW Driver {run_id}"},
        "vehicle_reg": f"PW-{run_id[:6].upper()}",
        "route_name": f"PW Route {run_id}",
        "trip_id": t_id,
        "created": created,
    }
    Path(state_file).write_text(json.dumps(state), encoding="utf-8")
    print(f"PW_SEED_OK run_id={run_id}")


async def cleanup(state_file: str) -> None:
    p = Path(state_file)
    if not p.exists():
        return
    state = json.loads(p.read_text(encoding="utf-8"))
    created = state["created"]

    await connect_to_mongo()
    db = get_database()
    t_oids = [ObjectId(i) for i in created["trips"] if ObjectId.is_valid(i)]
    v_oids = [ObjectId(i) for i in created["vehicles"] if ObjectId.is_valid(i)]
    d_oids = [ObjectId(i) for i in created["drivers"] if ObjectId.is_valid(i)]
    p_oids = [ObjectId(i) for i in created["parents"] if ObjectId.is_valid(i)]
    st_oids = [ObjectId(i) for i in created["students"] if ObjectId.is_valid(i)]
    rt_oids = [ObjectId(i) for i in created["routes"] if ObjectId.is_valid(i)]
    al_oids = [ObjectId(i) for i in created["allocations"] if ObjectId.is_valid(i)]
    dev_oids = [ObjectId(i) for i in created["gps_devices"] if ObjectId.is_valid(i)]

    if t_oids:
        await db.trip_attendance.delete_many({"trip_id": {"$in": t_oids}})
        await db.trip_events.delete_many({"trip_id": {"$in": t_oids}})
        await db.geofence_events.delete_many({"trip_id": {"$in": t_oids}})
        await db.notifications.delete_many({"trip_id": {"$in": t_oids}})
        await db.emergency_events.delete_many({"trip_id": {"$in": t_oids}})
        await db.trips.delete_many({"_id": {"$in": t_oids}})
    if st_oids:
        await db.transport_intentions.delete_many({"student_id": {"$in": st_oids}})
        await db.parent_requests.delete_many({"student_id": {"$in": st_oids}})
        await db.authorized_pickups.delete_many({"student_id": {"$in": st_oids}})
        await db.emergency_events.delete_many({"student_id": {"$in": st_oids}})
        await db.notifications.delete_many({"student_id": {"$in": st_oids}})
        await db.students.delete_many({"_id": {"$in": st_oids}})
    if v_oids:
        await db.vehicle_documents.delete_many({"vehicle_id": {"$in": v_oids}})
        await db.vehicle_live_locations.delete_many({"vehicle_id": {"$in": v_oids}})
        await db.gps_events.delete_many({"vehicle_id": {"$in": v_oids}})
        await db.vehicles.delete_many({"_id": {"$in": v_oids}})

    # Clean up any Phase 4 UI-created records tagged with run_id
    run_id = state.get("run_id")
    if run_id:
        pw4_rx = f"PW4-{run_id}"
        extra_st = await db.students.find({"admission_number": {"$regex": pw4_rx}}).to_list(20)
        for s in extra_st:
            await db.transport_intentions.delete_many({"student_id": s["_id"]})
            await db.parent_requests.delete_many({"student_id": s["_id"]})
            await db.authorized_pickups.delete_many({"student_id": s["_id"]})
            for pid in s.get("parent_ids", []):
                pdoc = await db.parents.find_one({"_id": pid})
                if pdoc and pw4_rx in (pdoc.get("full_name") or ""):
                    await db.parent_invitations.delete_many({"parent_id": pid})
                    await db.parents.delete_one({"_id": pid})
                    if pdoc.get("user_id"):
                        await db.refresh_tokens.delete_many({"user_id": pdoc["user_id"]})
                        await db.users.delete_one({"_id": pdoc["user_id"]})
            await db.students.delete_one({"_id": s["_id"]})
        await db.recurring_trip_schedules.delete_many({"name": {"$regex": pw4_rx}})
        await db.vehicle_documents.delete_many({"document_number": {"$regex": pw4_rx}})
    if dev_oids:
        await db.gps_devices.delete_many({"_id": {"$in": dev_oids}})
    if al_oids:
        await db.student_transport_allocations.delete_many({"_id": {"$in": al_oids}})
    if rt_oids:
        await db.route_stops.delete_many({"route_id": {"$in": rt_oids}})
        await db.routes.delete_many({"_id": {"$in": rt_oids}})

    u_oids = [ObjectId(i) for i in created.get("users", []) if ObjectId.is_valid(i)]
    if d_oids:
        docs = await db.drivers.find({"_id": {"$in": d_oids}}, {"user_id": 1}).to_list(10)
        u_oids.extend([d["user_id"] for d in docs if d.get("user_id")])
        await db.drivers.delete_many({"_id": {"$in": d_oids}})
    if p_oids:
        docs = await db.parents.find({"_id": {"$in": p_oids}}, {"user_id": 1}).to_list(10)
        u_oids.extend([x["user_id"] for x in docs if x.get("user_id")])
        await db.parents.delete_many({"_id": {"$in": p_oids}})
    if u_oids:
        await db.notifications.delete_many({"recipient_user_id": {"$in": u_oids}})
        await db.notification_preferences.delete_many({"user_id": {"$in": u_oids}})
        await db.refresh_tokens.delete_many({"user_id": {"$in": u_oids}})
        await db.users.delete_many({"_id": {"$in": u_oids}})

    await close_mongo_connection()
    p.unlink(missing_ok=True)
    print("PW_CLEANUP_OK")


if __name__ == "__main__":
    cmd = sys.argv[1]
    sf = sys.argv[2]
    if cmd == "seed":
        asyncio.run(seed(sf))
    elif cmd == "cleanup":
        asyncio.run(cleanup(sf))
