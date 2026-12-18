"""
SchoolRide — Phase 3 Live End-to-End & Security Verification Runner
Tests Parent Live Tracking, Scoped Parent WebSockets, Intelligent Notifications,
Emergency & SOS Workflows, Transport Analytics & CSV Export, Cross-School & IDOR
Security, and Live MongoDB Atlas Persistence, with safe cleanup of only its own
temporary records.

Usage:
    backend\.venv\Scripts\python.exe scripts\phase3_e2e_test.py
"""
import asyncio
import json
import os
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx
import websockets
from bson import ObjectId

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.core.security import hash_password
from app.database.mongodb import close_mongo_connection, connect_to_mongo, get_database


@dataclass
class TestResult:
    name: str
    status: str  # PASS | FAIL | BLOCKED
    detail: str = ""


@dataclass
class P3Context:
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    base_url: str = "http://localhost:8000"
    ws_url: str = "ws://localhost:8000/api/v1/ws/tracking"
    results: list[TestResult] = field(default_factory=list)
    created: dict[str, list[str]] = field(
        default_factory=lambda: {
            "schools": [],
            "users": [],
            "students": [],
            "parents": [],
            "drivers": [],
            "vehicles": [],
            "routes": [],
            "allocations": [],
            "gps_devices": [],
            "trips": [],
            "emergencies": [],
        }
    )

    def record(self, name: str, passed: bool, detail: str = "") -> None:
        self.results.append(TestResult(name=name, status="PASS" if passed else "FAIL", detail=detail))
        print(f"[{'PASS' if passed else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


async def login_and_activate(
    client: httpx.AsyncClient, role: str, identifier: str, password: str, new_password: Optional[str] = None
) -> tuple[str, str]:
    r = await client.post("/api/v1/auth/login", json={"role": role, "identifier": identifier, "password": password})
    assert r.status_code == 200, f"Login failed for {role}: {r.status_code}"
    data = r.json()
    token = data["access_token"]
    uid = data["user"]["id"]
    if data["user"].get("must_change_password") and new_password:
        c = await client.post(
            "/api/v1/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={"current_password": password, "new_password": new_password},
        )
        assert c.status_code == 200, c.text
        r2 = await client.post("/api/v1/auth/login", json={"role": role, "identifier": identifier, "password": new_password})
        assert r2.status_code == 200, r2.text
        token = r2.json()["access_token"]
    return token, uid


async def cleanup(ctx: P3Context) -> None:
    print("\n--- Cleaning up temporary Phase 3 E2E records ---")
    await connect_to_mongo()
    db = get_database()

    t_oids = [ObjectId(i) for i in ctx.created["trips"] if ObjectId.is_valid(i)]
    v_oids = [ObjectId(i) for i in ctx.created["vehicles"] if ObjectId.is_valid(i)]
    d_oids = [ObjectId(i) for i in ctx.created["drivers"] if ObjectId.is_valid(i)]
    p_oids = [ObjectId(i) for i in ctx.created["parents"] if ObjectId.is_valid(i)]
    st_oids = [ObjectId(i) for i in ctx.created["students"] if ObjectId.is_valid(i)]
    rt_oids = [ObjectId(i) for i in ctx.created["routes"] if ObjectId.is_valid(i)]
    al_oids = [ObjectId(i) for i in ctx.created["allocations"] if ObjectId.is_valid(i)]
    dev_oids = [ObjectId(i) for i in ctx.created["gps_devices"] if ObjectId.is_valid(i)]
    em_oids = [ObjectId(i) for i in ctx.created["emergencies"] if ObjectId.is_valid(i)]
    sch_oids = [ObjectId(i) for i in ctx.created["schools"] if ObjectId.is_valid(i)]
    u_oids = [ObjectId(i) for i in ctx.created["users"] if ObjectId.is_valid(i)]

    if t_oids:
        await db.trip_attendance.delete_many({"trip_id": {"$in": t_oids}})
        await db.trip_events.delete_many({"trip_id": {"$in": t_oids}})
        await db.geofence_events.delete_many({"trip_id": {"$in": t_oids}})
        await db.notifications.delete_many({"trip_id": {"$in": t_oids}})
        await db.trips.delete_many({"_id": {"$in": t_oids}})
    if em_oids:
        await db.emergency_events.delete_many({"_id": {"$in": em_oids}})
    if v_oids:
        await db.vehicle_live_locations.delete_many({"vehicle_id": {"$in": v_oids}})
        await db.gps_events.delete_many({"vehicle_id": {"$in": v_oids}})
        await db.vehicles.delete_many({"_id": {"$in": v_oids}})
    if dev_oids:
        await db.gps_devices.delete_many({"_id": {"$in": dev_oids}})
    if al_oids:
        await db.student_transport_allocations.delete_many({"_id": {"$in": al_oids}})
    if rt_oids:
        await db.route_stops.delete_many({"route_id": {"$in": rt_oids}})
        await db.routes.delete_many({"_id": {"$in": rt_oids}})
    if d_oids:
        docs = await db.drivers.find({"_id": {"$in": d_oids}}, {"user_id": 1}).to_list(20)
        u_oids.extend([d["user_id"] for d in docs if d.get("user_id")])
        await db.drivers.delete_many({"_id": {"$in": d_oids}})
    if p_oids:
        docs = await db.parents.find({"_id": {"$in": p_oids}}, {"user_id": 1}).to_list(20)
        u_oids.extend([p["user_id"] for p in docs if p.get("user_id")])
        await db.parents.delete_many({"_id": {"$in": p_oids}})
    if st_oids:
        await db.notifications.delete_many({"student_id": {"$in": st_oids}})
        await db.students.delete_many({"_id": {"$in": st_oids}})
    if u_oids:
        await db.notifications.delete_many({"recipient_user_id": {"$in": u_oids}})
        await db.notification_preferences.delete_many({"user_id": {"$in": u_oids}})
        await db.refresh_tokens.delete_many({"user_id": {"$in": u_oids}})
        await db.users.delete_many({"_id": {"$in": u_oids}})
    if sch_oids:
        await db.audit_logs.delete_many({"school_id": {"$in": sch_oids}})
        await db.schools.delete_many({"_id": {"$in": sch_oids}})

    await close_mongo_connection()
    print("[OK] Temporary Phase 3 E2E records cleaned up.")


async def run_phase3_e2e() -> int:
    settings = get_settings()
    admin_email = os.getenv("SCHOOLRIDE_ADMIN_EMAIL") or settings.ADMIN_EMAIL
    admin_password = os.getenv("SCHOOLRIDE_ADMIN_PASSWORD") or settings.ADMIN_PASSWORD
    base_url = (os.getenv("BACKEND_URL") or "http://localhost:8000").rstrip("/")
    ws_url = base_url.replace("http://", "ws://").replace("https://", "wss://") + "/api/v1/ws/tracking"

    if not admin_email or not admin_password:
        print("[BLOCKED] ADMIN_EMAIL and ADMIN_PASSWORD must be configured.")
        return 2

    ctx = P3Context(base_url=base_url, ws_url=ws_url)
    print(f"=== SchoolRide Phase 3 E2E Runner (run_id={ctx.run_id}) ===")

    try:
        # Seed a secondary isolated school directly for cross-school isolation testing
        await connect_to_mongo()
        db = get_database()
        now = datetime.now(timezone.utc)
        s2_res = await db.schools.insert_one(
            {
                "name": f"E2E School2 {ctx.run_id}",
                "address": "2 Isolation Way",
                "contact_number": "+1000000002",
                "transport_contact": "+1000000003",
                "location": {"type": "Point", "coordinates": [77.21, 28.61]},
                "academic_year": "2026-2027",
                "configuration": {},
                "created_at": now,
                "updated_at": now,
            }
        )
        ctx.created["schools"].append(str(s2_res.inserted_id))
        s2_email = f"admin2_{ctx.run_id}@e2e.local"
        s2_pw = f"Adm2!{ctx.run_id}"
        u2_res = await db.users.insert_one(
            {
                "school_id": s2_res.inserted_id,
                "role": "SCHOOL_ADMIN",
                "full_name": "School2 Admin",
                "email": s2_email,
                "password_hash": hash_password(s2_pw),
                "account_status": "ACTIVE",
                "must_change_password": False,
                "created_at": now,
                "updated_at": now,
            }
        )
        ctx.created["users"].append(str(u2_res.inserted_id))
        await close_mongo_connection()

        async with httpx.AsyncClient(base_url=base_url, timeout=15.0) as client:
            admin_token, admin_uid = await login_and_activate(client, "SCHOOL_ADMIN", admin_email, admin_password)
            admin_h = {"Authorization": f"Bearer {admin_token}"}
            admin2_token, _ = await login_and_activate(client, "SCHOOL_ADMIN", s2_email, s2_pw)
            admin2_h = {"Authorization": f"Bearer {admin2_token}"}

            # Create 2 students, 2 parents (Parent 1 linked to both children; Parent 2 linked to neither), 2 drivers, 2 vehicles
            st1 = (await client.post("/api/v1/students", headers=admin_h, json={"admission_number": f"P3S1-{ctx.run_id}", "full_name": f"Child One {ctx.run_id}", "class_name": "5", "division": "A", "residential_address": "100 Main Rd"})).json()["id"]
            st2 = (await client.post("/api/v1/students", headers=admin_h, json={"admission_number": f"P3S2-{ctx.run_id}", "full_name": f"Child Two {ctx.run_id}", "class_name": "3", "division": "B", "residential_address": "100 Main Rd"})).json()["id"]
            ctx.created["students"].extend([st1, st2])

            p1_mob = f"+9194{int(ctx.run_id, 16) % 100000000:08d}"
            p2_mob = f"+9193{int(ctx.run_id, 16) % 100000000:08d}"
            p1_id = (await client.post("/api/v1/parents", headers=admin_h, json={"full_name": f"Parent1 {ctx.run_id}", "mobile_number": p1_mob, "initial_password": f"Par1!{ctx.run_id}", "linked_student_ids": [st1, st2]})).json()["id"]
            p2_id = (await client.post("/api/v1/parents", headers=admin_h, json={"full_name": f"Parent2 {ctx.run_id}", "mobile_number": p2_mob, "initial_password": f"Par2!{ctx.run_id}", "linked_student_ids": []})).json()["id"]
            ctx.created["parents"].extend([p1_id, p2_id])

            p1_token, p1_uid = await login_and_activate(client, "PARENT", p1_mob, f"Par1!{ctx.run_id}", f"Par1New!{ctx.run_id}")
            p2_token, _ = await login_and_activate(client, "PARENT", p2_mob, f"Par2!{ctx.run_id}", f"Par2New!{ctx.run_id}")
            p1_h = {"Authorization": f"Bearer {p1_token}"}
            p2_h = {"Authorization": f"Bearer {p2_token}"}

            d1_mob = f"+9192{int(ctx.run_id, 16) % 100000000:08d}"
            d1_id = (await client.post("/api/v1/drivers", headers=admin_h, json={"full_name": f"Drv1 {ctx.run_id}", "mobile_number": d1_mob, "emergency_contact": "+919200000000", "license_number": f"P3L1-{ctx.run_id}", "license_expiry": "2030-12-31", "initial_password": f"Drv1!{ctx.run_id}"})).json()["id"]
            ctx.created["drivers"].append(d1_id)
            d1_token, _ = await login_and_activate(client, "DRIVER", d1_mob, f"Drv1!{ctx.run_id}", f"Drv1New!{ctx.run_id}")
            d1_h = {"Authorization": f"Bearer {d1_token}"}

            v1_id = (await client.post("/api/v1/vehicles", headers=admin_h, json={"registration_number": f"P3V1-{ctx.run_id[:5].upper()}", "vehicle_type": "BUS", "capacity": 10, "gps_tracking_source": "HARDWARE_DEVICE"})).json()["id"]
            v2_id = (await client.post("/api/v1/vehicles", headers=admin_h, json={"registration_number": f"P3V2-{ctx.run_id[:5].upper()}", "vehicle_type": "BUS", "capacity": 10, "gps_tracking_source": "SIMULATED"})).json()["id"]
            ctx.created["vehicles"].extend([v1_id, v2_id])
            await client.post(f"/api/v1/vehicles/{v1_id}/assign-driver", headers=admin_h, json={"driver_id": d1_id})

            mr_id = (await client.post("/api/v1/routes", headers=admin_h, json={"route_name": f"P3 Morning {ctx.run_id}", "route_type": "MORNING_PICKUP", "starting_location_name": "Depot", "starting_location": {"lat": 28.60, "lng": 77.20}, "assigned_vehicle_id": v1_id, "assigned_driver_id": d1_id})).json()["id"]
            ar_id = (await client.post("/api/v1/routes", headers=admin_h, json={"route_name": f"P3 Afternoon {ctx.run_id}", "route_type": "AFTERNOON_DROP", "starting_location_name": "School", "starting_location": {"lat": 28.6139, "lng": 77.209}, "assigned_vehicle_id": v1_id, "assigned_driver_id": d1_id})).json()["id"]
            ctx.created["routes"].extend([mr_id, ar_id])

            m_stop = (await client.post(f"/api/v1/routes/{mr_id}/stops", headers=admin_h, json={"stop_name": "P3 Stop M", "address": "100 Main Rd", "location": {"lat": 28.61, "lng": 77.21}, "geofence_radius_meters": 100})).json()["stops"][0]["id"]
            a_stop = (await client.post(f"/api/v1/routes/{ar_id}/stops", headers=admin_h, json={"stop_name": "P3 Stop A", "address": "100 Main Rd", "location": {"lat": 28.62, "lng": 77.22}, "geofence_radius_meters": 100})).json()["stops"][0]["id"]

            for sid_str in (st1, st2):
                al = (await client.post("/api/v1/allocations", headers=admin_h, json={"student_id": sid_str, "vehicle_id": v1_id, "morning_route_id": mr_id, "morning_stop_id": m_stop, "afternoon_route_id": ar_id, "afternoon_stop_id": a_stop})).json()["id"]
                ctx.created["allocations"].append(al)

            dev = (await client.post("/api/v1/gps/devices", headers=admin_h, json={"vehicle_id": v1_id, "device_identifier": f"IMEI-P3-{ctx.run_id}"})).json()
            ctx.created["gps_devices"].append(dev["id"])

            t_id = (await client.post("/api/v1/trips", headers=admin_h, json={"vehicle_id": v1_id, "driver_id": d1_id, "route_id": mr_id, "trip_type": "MORNING_PICKUP", "scheduled_date": now.date().isoformat(), "scheduled_start_time": "07:30", "mark_ready": True})).json()["id"]
            ctx.created["trips"].append(t_id)
            await client.post(f"/api/v1/trips/{t_id}/start", headers=d1_h)

            # --- MODULE 1: PARENT LIVE TRACKING & WEBSOCKET SCOPING ---
            unauth_p = await client.get(f"/api/v1/parent/children/{st1}/live-tracking")
            ctx.record("Unauthenticated parent access rejected (401)", unauth_p.status_code == 401)

            children_res = await client.get("/api/v1/parent/my-children", headers=p1_h)
            ctx.record("Parent fetches multiple linked children", children_res.status_code == 200 and len(children_res.json()["items"]) == 2)

            idor_res = await client.get(f"/api/v1/parent/children/{st1}/live-tracking", headers=p2_h)
            ctx.record("Parent 2 blocked from Parent 1 student (IDOR 403)", idor_res.status_code == 403)

            ws_p1_got_v1 = False
            ws_p1_got_v2 = False
            ws_p1_got_notif = False
            async with websockets.connect(ws_url) as ws_p1:
                await ws_p1.send(json.dumps({"type": "auth", "token": p1_token}))
                assert json.loads(await ws_p1.recv()).get("type") == "auth_ok"

                t0 = datetime.now(timezone.utc) - timedelta(seconds=20)
                # Send GPS for v1 (linked) at Stop M -> triggers geofence approaching notification + WS update
                await client.post("/api/v1/gps/hardware/ingest", headers={"X-Device-Key": dev["api_key_plaintext"]}, json={"device_identifier": dev["device_identifier"], "latitude": 28.61, "longitude": 77.21, "speed": 20.0, "accuracy": 8.0, "recorded_at": t0.isoformat()})
                # Send SIMULATED GPS for v2 (unrelated vehicle in same school!)
                await client.post("/api/v1/gps/ingest", headers=admin_h, json={"vehicle_id": v2_id, "latitude": 28.65, "longitude": 77.25, "speed": 15.0, "recorded_at": t0.isoformat(), "source_type": "SIMULATED"})

                # Mark st1 boarded & st2 absent
                await client.post("/api/v1/attendance/board", headers=d1_h, json={"trip_id": t_id, "student_id": st1})
                await client.post("/api/v1/attendance/absent", headers=d1_h, json={"trip_id": t_id, "student_id": st2})

                # Read WS messages for 2 seconds
                end_t = asyncio.get_event_loop().time() + 2.0
                while asyncio.get_event_loop().time() < end_t:
                    try:
                        raw = await asyncio.wait_for(ws_p1.recv(), timeout=0.5)
                        msg = json.loads(raw)
                        if msg.get("type") == "VEHICLE_LOCATION_UPDATE":
                            if msg.get("vehicle_id") == v1_id:
                                ws_p1_got_v1 = True
                            elif msg.get("vehicle_id") == v2_id:
                                ws_p1_got_v2 = True
                        elif msg.get("type") == "NOTIFICATION_CREATED":
                            ws_p1_got_notif = True
                    except asyncio.TimeoutError:
                        break

            ctx.record("Parent WS receives linked vehicle GPS & blocks unrelated vehicle", ws_p1_got_v1 and not ws_p1_got_v2)
            ctx.record("Parent WS receives real-time NOTIFICATION_CREATED", ws_p1_got_notif)

            live_tr = await client.get(f"/api/v1/parent/children/{st1}/live-tracking", headers=p1_h)
            tr_data = live_tr.json()["transport"]
            ctx.record(
                "Parent live-tracking returns GPS, trip, ETA, morning/afternoon & attendance",
                live_tr.status_code == 200
                and tr_data["live_location"]["latitude"] == 28.61
                and tr_data["active_trip"]["status"] == "IN_PROGRESS"
                and tr_data["eta"] is not None
                and tr_data["attendance"]["status"] == "BOARDED"
                and tr_data["morning_stop"] is not None
                and tr_data["afternoon_stop"] is not None,
            )

            # Drop off st1, trigger route deviation, and complete trip
            await client.post("/api/v1/attendance/drop-off", headers=d1_h, json={"trip_id": t_id, "student_id": st1})
            for idx in range(3):
                await client.post("/api/v1/gps/hardware/ingest", headers={"X-Device-Key": dev["api_key_plaintext"]}, json={"device_identifier": dev["device_identifier"], "latitude": 28.66, "longitude": 77.26, "speed": 30.0, "accuracy": 8.0, "recorded_at": (t0 + timedelta(seconds=(idx + 1) * 3)).isoformat()})
            await client.post(f"/api/v1/trips/{t_id}/complete", headers=d1_h)

            # Allow background notification tasks a moment to persist
            await asyncio.sleep(0.4)

            # --- MODULE 2: NOTIFICATIONS ---
            p1_notifs = (await client.get("/api/v1/notifications?page=1&page_size=50", headers=p1_h)).json()["items"]
            p1_types = {n["notification_type"] for n in p1_notifs}
            expected_p1_types = {"TRIP_STARTED", "BUS_APPROACHING", "STUDENT_BOARDED", "STUDENT_ABSENT", "STUDENT_DROPPED_OFF", "TRIP_COMPLETED"}
            ctx.record("All trip/attendance/geofence parent notifications generated", expected_p1_types.issubset(p1_types), f"found={sorted(p1_types)}")

            adm_notifs = (await client.get("/api/v1/notifications?page=1&page_size=50", headers=admin_h)).json()["items"]
            adm_types = {n["notification_type"] for n in adm_notifs}
            ctx.record("Admin received ROUTE_DEVIATION notification", "ROUTE_DEVIATION" in adm_types)

            # Parent 2 cannot mark Parent 1's notification read
            n_id = p1_notifs[0]["id"]
            p2_read = await client.post(f"/api/v1/notifications/{n_id}/read", headers=p2_h)
            ctx.record("Parent 2 blocked from Parent 1 notification (404)", p2_read.status_code == 404)

            await client.post(f"/api/v1/notifications/{n_id}/read", headers=p1_h)
            await client.post("/api/v1/notifications/read-all", headers=p1_h)
            unread_after = (await client.get("/api/v1/notifications/unread-count", headers=p1_h)).json()["unread_count"]
            pref_upd = await client.put("/api/v1/notifications/preferences", headers=p1_h, json={"muted_types": ["TRIP_SCHEDULED"]})
            ctx.record("Notification read, read-all & preferences work", unread_after == 0 and pref_upd.status_code == 200)

            # --- MODULE 3: EMERGENCY & SOS ---
            # Start a second quick trip for SOS testing (since t_id is COMPLETED)
            t2_id = (await client.post("/api/v1/trips", headers=admin_h, json={"vehicle_id": v1_id, "driver_id": d1_id, "route_id": ar_id, "trip_type": "AFTERNOON_DROP", "scheduled_date": now.date().isoformat(), "scheduled_start_time": "14:30", "mark_ready": True})).json()["id"]
            ctx.created["trips"].append(t2_id)
            await client.post(f"/api/v1/trips/{t2_id}/start", headers=d1_h)

            sos = await client.post("/api/v1/emergencies/sos", headers=d1_h, json={"trip_id": t2_id, "category": "MEDICAL", "description": "E2E SOS test"})
            assert sos.status_code == 201, sos.text
            sos_id = sos.json()["id"]
            ctx.created["emergencies"].append(sos_id)
            dup_sos = await client.post("/api/v1/emergencies/sos", headers=d1_h, json={"trip_id": t2_id, "category": "MEDICAL"})
            ctx.record("Driver SOS created with last GPS & 60s duplicate blocked (409)", sos.json()["last_known_location"] is not None and dup_sos.status_code == 409)

            con_ok = await client.post("/api/v1/emergencies/concern", headers=p1_h, json={"student_id": st1, "category": "DELAY_CONCERN", "description": "E2E concern"})
            assert con_ok.status_code == 201, con_ok.text
            ctx.created["emergencies"].append(con_ok.json()["id"])
            con_idor = await client.post("/api/v1/emergencies/concern", headers=p2_h, json={"student_id": st1, "category": "DELAY_CONCERN", "description": "Unauthorized"})
            ctx.record("Parent concern works for linked child & blocks unrelated (403)", con_idor.status_code == 403)

            ack_res = await client.put(f"/api/v1/emergencies/{sos_id}", headers=admin_h, json={"status": "ACKNOWLEDGED", "assigned_admin_id": admin_uid, "investigation_note": "Contacted driver"})
            cls_res = await client.put(f"/api/v1/emergencies/{sos_id}", headers=admin_h, json={"status": "CLOSED", "resolution_notes": "Resolved cleanly"})
            s2_emg = await client.put(f"/api/v1/emergencies/{sos_id}", headers=admin2_h, json={"status": "OPEN"})
            ctx.record("Admin emergency workflow & cross-school isolation (404)", ack_res.json()["status"] == "ACKNOWLEDGED" and cls_res.json()["status"] == "CLOSED" and s2_emg.status_code == 404)

            await client.post(f"/api/v1/trips/{t2_id}/complete", headers=d1_h)

            # --- MODULE 4: ANALYTICS & CSV EXPORT ---
            ov = (await client.get("/api/v1/reports/overview", headers=admin_h)).json()
            ov2 = (await client.get("/api/v1/reports/overview", headers=admin2_h)).json()
            csv_inc = await client.get("/api/v1/reports/export.csv?report_type=incidents", headers=admin_h)
            csv_inc2 = await client.get("/api/v1/reports/export.csv?report_type=incidents", headers=admin2_h)
            ctx.record(
                "Analytics overview, school isolation & CSV export verified",
                ov["trips"]["completed"] >= 2
                and ov["emergencies"]["resolved"] >= 1
                and ov2["trips"]["total"] == 0
                and "E2E SOS test" in csv_inc.text
                and "E2E SOS test" not in csv_inc2.text,
            )

        # --- ATLAS PERSISTENCE CHECK ---
        await connect_to_mongo()
        db = get_database()
        n_cnt = await db.notifications.count_documents({"trip_id": ObjectId(t_id)})
        e_cnt = await db.emergency_events.count_documents({"_id": ObjectId(sos_id)})
        p_cnt = await db.notification_preferences.count_documents({"user_id": ObjectId(p1_uid)})
        n_idx = await db.notifications.index_information()
        e_idx = await db.emergency_events.index_information()
        await close_mongo_connection()
        ctx.record(
            "MongoDB Atlas Phase 3 persistence & indexes verified",
            n_cnt >= 6 and e_cnt == 1 and p_cnt == 1 and "idx_notif_dedup_unique" in n_idx and "idx_emerg_school_status" in e_idx,
            f"trip_notifs={n_cnt}",
        )
    finally:
        await cleanup(ctx)

    passed = sum(1 for r in ctx.results if r.status == "PASS")
    failed = sum(1 for r in ctx.results if r.status == "FAIL")
    print(f"\n=== PHASE 3 E2E SUMMARY: {passed}/{len(ctx.results)} PASSED, {failed} FAILED ===")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run_phase3_e2e()))
