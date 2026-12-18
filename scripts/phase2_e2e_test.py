"""
SchoolRide — Phase 2 Automated End-to-End Test Runner
Communicates with the running FastAPI backend over HTTP & WebSockets,
verifies live MongoDB Atlas persistence & indexes, and cleans up ONLY
temporary records created by this test run.

Usage:
    backend\.venv\Scripts\python.exe scripts\phase2_e2e_test.py
"""
import asyncio
import json
import os
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
import websockets
from bson import ObjectId

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.database.mongodb import close_mongo_connection, connect_to_mongo, get_database


@dataclass
class TestResult:
    name: str
    status: str  # PASS | FAIL | BLOCKED
    detail: str = ""


@dataclass
class E2EContext:
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    base_url: str = "http://localhost:8000"
    ws_url: str = "ws://localhost:8000/api/v1/ws/tracking"
    results: list[TestResult] = field(default_factory=list)
    created_ids: dict[str, list[str]] = field(
        default_factory=lambda: {
            "students": [],
            "parents": [],
            "drivers": [],
            "vehicles": [],
            "routes": [],
            "allocations": [],
            "gps_devices": [],
            "trips": [],
        }
    )

    def record(self, name: str, passed: bool, detail: str = "") -> None:
        self.results.append(TestResult(name=name, status="PASS" if passed else "FAIL", detail=detail))
        tag = "PASS" if passed else "FAIL"
        print(f"[{tag}] {name}" + (f" — {detail}" if detail else ""))


async def login_and_change_if_needed(
    client: httpx.AsyncClient, role: str, identifier: str, password: str, new_password: Optional[str] = None
) -> str:
    resp = await client.post(
        "/api/v1/auth/login",
        json={"role": role, "identifier": identifier, "password": password},
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Login failed for {role}: HTTP {resp.status_code}")
    data = resp.json()
    token = data["access_token"]
    if data["user"].get("must_change_password") and new_password:
        chg = await client.post(
            "/api/v1/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={"current_password": password, "new_password": new_password},
        )
        if chg.status_code != 200:
            raise RuntimeError(f"Password change failed for {role}: HTTP {chg.status_code}")
        resp2 = await client.post(
            "/api/v1/auth/login",
            json={"role": role, "identifier": identifier, "password": new_password},
        )
        if resp2.status_code != 200:
            raise RuntimeError(f"Re-login failed for {role}: HTTP {resp2.status_code}")
        token = resp2.json()["access_token"]
    return token


async def cleanup_created_records(ctx: E2EContext) -> None:
    print("\n--- Cleaning up temporary E2E test records ---")
    await connect_to_mongo()
    db = get_database()

    trip_oids = [ObjectId(i) for i in ctx.created_ids["trips"] if ObjectId.is_valid(i)]
    veh_oids = [ObjectId(i) for i in ctx.created_ids["vehicles"] if ObjectId.is_valid(i)]
    drv_oids = [ObjectId(i) for i in ctx.created_ids["drivers"] if ObjectId.is_valid(i)]
    par_oids = [ObjectId(i) for i in ctx.created_ids["parents"] if ObjectId.is_valid(i)]
    st_oids = [ObjectId(i) for i in ctx.created_ids["students"] if ObjectId.is_valid(i)]
    rt_oids = [ObjectId(i) for i in ctx.created_ids["routes"] if ObjectId.is_valid(i)]
    al_oids = [ObjectId(i) for i in ctx.created_ids["allocations"] if ObjectId.is_valid(i)]
    dev_oids = [ObjectId(i) for i in ctx.created_ids["gps_devices"] if ObjectId.is_valid(i)]

    if trip_oids:
        await db.trip_attendance.delete_many({"trip_id": {"$in": trip_oids}})
        await db.trip_events.delete_many({"trip_id": {"$in": trip_oids}})
        await db.geofence_events.delete_many({"trip_id": {"$in": trip_oids}})
        await db.trips.delete_many({"_id": {"$in": trip_oids}})
    if veh_oids:
        await db.vehicle_live_locations.delete_many({"vehicle_id": {"$in": veh_oids}})
        await db.gps_events.delete_many({"vehicle_id": {"$in": veh_oids}})
        await db.vehicles.delete_many({"_id": {"$in": veh_oids}})
    if dev_oids:
        await db.gps_devices.delete_many({"_id": {"$in": dev_oids}})
    if al_oids:
        await db.student_transport_allocations.delete_many({"_id": {"$in": al_oids}})
    if rt_oids:
        await db.route_stops.delete_many({"route_id": {"$in": rt_oids}})
        await db.routes.delete_many({"_id": {"$in": rt_oids}})
    if drv_oids:
        drv_docs = await db.drivers.find({"_id": {"$in": drv_oids}}, {"user_id": 1}).to_list(50)
        u_ids = [d["user_id"] for d in drv_docs if d.get("user_id")]
        await db.drivers.delete_many({"_id": {"$in": drv_oids}})
        if u_ids:
            await db.refresh_tokens.delete_many({"user_id": {"$in": u_ids}})
            await db.users.delete_many({"_id": {"$in": u_ids}})
    if par_oids:
        par_docs = await db.parents.find({"_id": {"$in": par_oids}}, {"user_id": 1}).to_list(50)
        u_ids = [p["user_id"] for p in par_docs if p.get("user_id")]
        await db.parents.delete_many({"_id": {"$in": par_oids}})
        if u_ids:
            await db.refresh_tokens.delete_many({"user_id": {"$in": u_ids}})
            await db.users.delete_many({"_id": {"$in": u_ids}})
    if st_oids:
        await db.students.delete_many({"_id": {"$in": st_oids}})

    await close_mongo_connection()
    print("[OK] Temporary E2E records cleaned up.")


async def run_e2e() -> int:
    settings = get_settings()
    admin_email = os.getenv("SCHOOLRIDE_ADMIN_EMAIL") or settings.ADMIN_EMAIL
    admin_password = os.getenv("SCHOOLRIDE_ADMIN_PASSWORD") or settings.ADMIN_PASSWORD
    base_url = (os.getenv("BACKEND_URL") or "http://localhost:8000").rstrip("/")
    ws_url = base_url.replace("http://", "ws://").replace("https://", "wss://") + "/api/v1/ws/tracking"

    if not admin_email or not admin_password:
        print("[BLOCKED] ADMIN_EMAIL and ADMIN_PASSWORD must be configured in .env or environment.")
        return 2

    ctx = E2EContext(base_url=base_url, ws_url=ws_url)
    print(f"=== SchoolRide Phase 2 E2E Runner (run_id={ctx.run_id}) ===")

    try:
        async with httpx.AsyncClient(base_url=base_url, timeout=15.0) as client:
            # 1. Health & Admin Login
            health = await client.get("/health")
            ctx.record("Backend /health check", health.status_code == 200 and health.json().get("mongodb") == "connected", str(health.json()))

            admin_token = await login_and_change_if_needed(client, "SCHOOL_ADMIN", admin_email, admin_password)
            admin_h = {"Authorization": f"Bearer {admin_token}"}
            me = await client.get("/api/v1/auth/me", headers=admin_h)
            ctx.record("Admin authentication & /auth/me", me.status_code == 200)

            # 2. Discover existing master data (read-only)
            existing_students = await client.get("/api/v1/students", headers=admin_h)
            existing_trips = await client.get("/api/v1/trips", headers=admin_h)
            ctx.record(
                "Discover existing master data (read-only)",
                existing_students.status_code == 200 and existing_trips.status_code == 200,
                f"existing_students={existing_students.json().get('total')}, existing_trips={existing_trips.json().get('total')}",
            )

            # 3. Create isolated temporary test records
            st_res = await client.post(
                "/api/v1/students",
                headers=admin_h,
                json={
                    "admission_number": f"E2E-{ctx.run_id}",
                    "full_name": f"E2E Student {ctx.run_id}",
                    "class_name": "5",
                    "division": "E2E",
                    "residential_address": "100 E2E Test Lane",
                    "home_location": {"lat": 28.6100, "lng": 77.2100},
                },
            )
            assert st_res.status_code == 201, st_res.text
            st_id = st_res.json()["id"]
            ctx.created_ids["students"].append(st_id)

            par_mobile = f"+9197{int(ctx.run_id, 16) % 100000000:08d}"
            par_init_pw = f"E2EPar!{ctx.run_id}"
            par_new_pw = f"E2EParNew!{ctx.run_id}"
            par_res = await client.post(
                "/api/v1/parents",
                headers=admin_h,
                json={
                    "full_name": f"E2E Parent {ctx.run_id}",
                    "mobile_number": par_mobile,
                    "initial_password": par_init_pw,
                    "linked_student_ids": [st_id],
                },
            )
            assert par_res.status_code == 201, par_res.text
            ctx.created_ids["parents"].append(par_res.json()["id"])
            parent_token = await login_and_change_if_needed(client, "PARENT", par_mobile, par_init_pw, par_new_pw)

            drv_mobile = f"+9196{int(ctx.run_id, 16) % 100000000:08d}"
            drv_init_pw = f"E2EDrv!{ctx.run_id}"
            drv_new_pw = f"E2EDrvNew!{ctx.run_id}"
            drv_res = await client.post(
                "/api/v1/drivers",
                headers=admin_h,
                json={
                    "full_name": f"E2E Driver {ctx.run_id}",
                    "mobile_number": drv_mobile,
                    "emergency_contact": "+919600000000",
                    "license_number": f"E2ELIC-{ctx.run_id}",
                    "license_expiry": "2030-12-31",
                    "initial_password": drv_init_pw,
                },
            )
            assert drv_res.status_code == 201, drv_res.text
            drv_id = drv_res.json()["id"]
            ctx.created_ids["drivers"].append(drv_id)
            drv_token = await login_and_change_if_needed(client, "DRIVER", drv_mobile, drv_init_pw, drv_new_pw)
            drv_h = {"Authorization": f"Bearer {drv_token}"}

            veh_res = await client.post(
                "/api/v1/vehicles",
                headers=admin_h,
                json={
                    "registration_number": f"E2E-{ctx.run_id[:6].upper()}",
                    "vehicle_type": "BUS",
                    "capacity": 10,
                    "gps_tracking_source": "HARDWARE_DEVICE",
                },
            )
            assert veh_res.status_code == 201, veh_res.text
            veh_id = veh_res.json()["id"]
            ctx.created_ids["vehicles"].append(veh_id)

            await client.post(f"/api/v1/vehicles/{veh_id}/assign-driver", headers=admin_h, json={"driver_id": drv_id})

            # Morning & Afternoon routes
            mr_res = await client.post(
                "/api/v1/routes",
                headers=admin_h,
                json={
                    "route_name": f"E2E Morning {ctx.run_id}",
                    "route_type": "MORNING_PICKUP",
                    "starting_location_name": "E2E Depot",
                    "starting_location": {"lat": 28.6000, "lng": 77.2000},
                    "assigned_vehicle_id": veh_id,
                    "assigned_driver_id": drv_id,
                },
            )
            mr_id = mr_res.json()["id"]
            ctx.created_ids["routes"].append(mr_id)
            mr_stop_res = await client.post(
                f"/api/v1/routes/{mr_id}/stops",
                headers=admin_h,
                json={
                    "stop_name": "E2E Stop 1",
                    "address": "100 E2E Lane",
                    "location": {"lat": 28.6100, "lng": 77.2100},
                    "geofence_radius_meters": 100,
                },
            )
            mr_stop_id = mr_stop_res.json()["stops"][0]["id"]

            ar_res = await client.post(
                "/api/v1/routes",
                headers=admin_h,
                json={
                    "route_name": f"E2E Afternoon {ctx.run_id}",
                    "route_type": "AFTERNOON_DROP",
                    "starting_location_name": "School Gate",
                    "starting_location": {"lat": 28.6139, "lng": 77.2090},
                    "assigned_vehicle_id": veh_id,
                    "assigned_driver_id": drv_id,
                },
            )
            ar_id = ar_res.json()["id"]
            ctx.created_ids["routes"].append(ar_id)
            ar_stop_res = await client.post(
                f"/api/v1/routes/{ar_id}/stops",
                headers=admin_h,
                json={
                    "stop_name": "E2E Afternoon Stop",
                    "address": "200 E2E Ave",
                    "location": {"lat": 28.6200, "lng": 77.2200},
                    "geofence_radius_meters": 100,
                },
            )
            ar_stop_id = ar_stop_res.json()["stops"][0]["id"]

            al_res = await client.post(
                "/api/v1/allocations",
                headers=admin_h,
                json={
                    "student_id": st_id,
                    "vehicle_id": veh_id,
                    "morning_route_id": mr_id,
                    "morning_stop_id": mr_stop_id,
                    "afternoon_route_id": ar_id,
                    "afternoon_stop_id": ar_stop_id,
                },
            )
            assert al_res.status_code == 201, al_res.text
            ctx.created_ids["allocations"].append(al_res.json()["id"])
            ctx.record("Create isolated E2E master data & allocation", True)

            # 4. GPS Device Registration & Auth Security
            dev_res = await client.post(
                "/api/v1/gps/devices",
                headers=admin_h,
                json={"vehicle_id": veh_id, "device_identifier": f"IMEI-E2E-{ctx.run_id}", "manufacturer": "Simulated"},
            )
            assert dev_res.status_code == 201, dev_res.text
            dev_id = dev_res.json()["id"]
            dev_ident = dev_res.json()["device_identifier"]
            dev_api_key = dev_res.json()["api_key_plaintext"]  # kept in memory only, never logged
            ctx.created_ids["gps_devices"].append(dev_id)
            ctx.record("Register test GPS device via API", bool(dev_api_key))

            bad_key_res = await client.post(
                "/api/v1/gps/hardware/ingest",
                headers={"X-Device-Key": "invalid-key-000"},
                json={
                    "device_identifier": dev_ident,
                    "latitude": 28.6100,
                    "longitude": 77.2100,
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                },
            )
            ctx.record("Reject unauthorized GPS device key (401)", bad_key_res.status_code == 401)

            # 5. Create Morning & Afternoon Trips
            t_morn_res = await client.post(
                "/api/v1/trips",
                headers=admin_h,
                json={
                    "vehicle_id": veh_id,
                    "driver_id": drv_id,
                    "route_id": mr_id,
                    "trip_type": "MORNING_PICKUP",
                    "scheduled_date": datetime.now(timezone.utc).date().isoformat(),
                    "scheduled_start_time": "07:30",
                    "mark_ready": True,
                },
            )
            assert t_morn_res.status_code == 201, t_morn_res.text
            t_morn_id = t_morn_res.json()["id"]
            ctx.created_ids["trips"].append(t_morn_id)

            t_aft_res = await client.post(
                "/api/v1/trips",
                headers=admin_h,
                json={
                    "vehicle_id": veh_id,
                    "driver_id": drv_id,
                    "route_id": ar_id,
                    "trip_type": "AFTERNOON_DROP",
                    "scheduled_date": datetime.now(timezone.utc).date().isoformat(),
                    "scheduled_start_time": "14:30",
                    "mark_ready": False,
                },
            )
            assert t_aft_res.status_code == 201, t_aft_res.text
            t_aft_id = t_aft_res.json()["id"]
            ctx.created_ids["trips"].append(t_aft_id)

            # Lifecycle: READY -> IN_PROGRESS -> PAUSED -> IN_PROGRESS
            s_res = await client.post(f"/api/v1/trips/{t_morn_id}/start", headers=drv_h)
            p_res = await client.post(f"/api/v1/trips/{t_morn_id}/pause", headers=drv_h)
            r_res = await client.post(f"/api/v1/trips/{t_morn_id}/resume", headers=drv_h)
            conflict_res = await client.post(f"/api/v1/trips/{t_aft_id}/start", headers=drv_h)
            ctx.record(
                "Trip lifecycle (READY->IN_PROGRESS->PAUSED->IN_PROGRESS) & conflict rejection",
                s_res.status_code == 200 and p_res.status_code == 200 and r_res.status_code == 200 and conflict_res.status_code == 409,
            )

            # 6. WebSocket First-Message Auth & Live Broadcast
            ws_parent_rejected = False
            try:
                async with websockets.connect(ws_url) as ws_p:
                    await ws_p.send(json.dumps({"type": "auth", "token": parent_token}))
                    await ws_p.recv()
            except websockets.exceptions.ConnectionClosedError as exc:
                ws_parent_rejected = exc.code == 4003
            ctx.record("WebSocket rejects PARENT role (4003)", ws_parent_rejected)

            ws_invalid_rejected = False
            try:
                async with websockets.connect(ws_url) as ws_bad:
                    await ws_bad.send(json.dumps({"type": "auth", "token": "bad.token.value"}))
                    await ws_bad.recv()
            except websockets.exceptions.ConnectionClosedError as exc:
                ws_invalid_rejected = exc.code == 4001
            ctx.record("WebSocket rejects invalid JWT (4001)", ws_invalid_rejected)

            ws_received_update = False
            async with websockets.connect(ws_url) as ws_admin:
                await ws_admin.send(json.dumps({"type": "auth", "token": admin_token}))
                auth_ok = json.loads(await ws_admin.recv())
                assert auth_ok.get("type") == "auth_ok"
                await ws_admin.send("ping")
                pong = json.loads(await ws_admin.recv())
                assert pong.get("type") == "pong"

                # Send GPS Point 1 at E2E Stop 1 (28.6100, 77.2100)
                t0 = datetime.now(timezone.utc) - timedelta(seconds=30)
                g1 = await client.post(
                    "/api/v1/gps/hardware/ingest",
                    headers={"X-Device-Key": dev_api_key},
                    json={
                        "device_identifier": dev_ident,
                        "latitude": 28.6100,
                        "longitude": 77.2100,
                        "speed": 18.0,
                        "accuracy": 10.0,
                        "recorded_at": t0.isoformat(),
                    },
                )
                assert g1.status_code == 200, g1.text

                # Wait for WS broadcast for our test vehicle
                for _ in range(5):
                    raw_msg = await asyncio.wait_for(ws_admin.recv(), timeout=5.0)
                    msg = json.loads(raw_msg)
                    if msg.get("type") == "VEHICLE_LOCATION_UPDATE" and msg.get("vehicle_id") == veh_id:
                        ws_received_update = True
                        break
            ctx.record("WebSocket first-message auth, ping/pong & live GPS broadcast", ws_received_update)

            # 7. GPS Validation: Duplicate, Out-of-order, Stale, Invalid Coords
            dup_res = await client.post(
                "/api/v1/gps/hardware/ingest",
                headers={"X-Device-Key": dev_api_key},
                json={
                    "device_identifier": dev_ident,
                    "latitude": 28.6100,
                    "longitude": 77.2100,
                    "speed": 18.0,
                    "recorded_at": t0.isoformat(),
                },
            )
            ooo_res = await client.post(
                "/api/v1/gps/hardware/ingest",
                headers={"X-Device-Key": dev_api_key},
                json={
                    "device_identifier": dev_ident,
                    "latitude": 28.6100,
                    "longitude": 77.2100,
                    "speed": 18.0,
                    "recorded_at": (t0 - timedelta(seconds=5)).isoformat(),
                },
            )
            stale_res = await client.post(
                "/api/v1/gps/hardware/ingest",
                headers={"X-Device-Key": dev_api_key},
                json={
                    "device_identifier": dev_ident,
                    "latitude": 28.6100,
                    "longitude": 77.2100,
                    "speed": 18.0,
                    "recorded_at": (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat(),
                },
            )
            bad_coord_res = await client.post(
                "/api/v1/gps/ingest",
                headers=drv_h,
                json={
                    "vehicle_id": veh_id,
                    "latitude": 120.0,
                    "longitude": 77.2100,
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                    "source_type": "DRIVER_MOBILE",
                },
            )
            ctx.record(
                "GPS duplicate (409), out-of-order (409), stale (400), invalid coords (422)",
                dup_res.status_code == 409 and ooo_res.status_code == 409 and stale_res.status_code == 400 and bad_coord_res.status_code == 422,
            )

            # 8. Geofence Exit & Route Deviation
            t1 = t0 + timedelta(seconds=5)
            await client.post(
                "/api/v1/gps/hardware/ingest",
                headers={"X-Device-Key": dev_api_key},
                json={
                    "device_identifier": dev_ident,
                    "latitude": 28.6130,
                    "longitude": 77.2130,
                    "speed": 28.0,
                    "accuracy": 10.0,
                    "recorded_at": t1.isoformat(),
                },
            )
            gf_res = await client.get(f"/api/v1/geofences/trips/{t_morn_id}/events", headers=admin_h)
            gf_types = {e["event_type"] for e in gf_res.json()}
            ctx.record("Geofence STOP_ARRIVAL & STOP_DEPARTURE events", gf_types == {"STOP_ARRIVAL", "STOP_DEPARTURE"})

            for idx in range(3):
                ti = t1 + timedelta(seconds=(idx + 1) * 3)
                await client.post(
                    "/api/v1/gps/hardware/ingest",
                    headers={"X-Device-Key": dev_api_key},
                    json={
                        "device_identifier": dev_ident,
                        "latitude": 28.6500,
                        "longitude": 77.2500,
                        "speed": 35.0,
                        "accuracy": 10.0,
                        "recorded_at": ti.isoformat(),
                    },
                )
            trip_dev = (await client.get(f"/api/v1/trips/{t_morn_id}", headers=admin_h)).json()
            ctx.record("Route deviation detection (DEVIATED after consecutive readings)", trip_dev["deviation_status"] == "DEVIATED")

            # 9. ETA & Live Fleet
            eta_res = await client.get(f"/api/v1/monitoring/trips/{t_morn_id}/eta", headers=admin_h)
            fleet_res = await client.get("/api/v1/monitoring/live-fleet", headers=admin_h)
            fleet_veh = next((v for v in fleet_res.json() if v["vehicle_id"] == veh_id), None)
            ctx.record(
                "ETA calculation & Live Fleet monitoring",
                eta_res.status_code == 200 and fleet_veh is not None and fleet_veh["gps_connection_status"] == "LIVE",
                f"eta_mode={eta_res.json().get('eta_mode')}",
            )

            # 10. Attendance Lifecycle & Idempotency
            bad_drop = await client.post("/api/v1/attendance/drop-off", headers=drv_h, json={"trip_id": t_morn_id, "student_id": st_id})
            board_1 = await client.post(
                "/api/v1/attendance/board",
                headers=drv_h,
                json={"trip_id": t_morn_id, "student_id": st_id, "idempotency_key": f"idem-{ctx.run_id}"},
            )
            board_replay = await client.post(
                "/api/v1/attendance/board",
                headers=drv_h,
                json={"trip_id": t_morn_id, "student_id": st_id, "idempotency_key": f"idem-{ctx.run_id}"},
            )
            drop_ok = await client.post("/api/v1/attendance/drop-off", headers=drv_h, json={"trip_id": t_morn_id, "student_id": st_id})
            corr_ok = await client.put(
                f"/api/v1/attendance/trips/{t_morn_id}/students/{st_id}/correct",
                headers=admin_h,
                json={"status": "EXCEPTION", "note": "E2E audit correction test"},
            )
            comp_morn = await client.post(f"/api/v1/trips/{t_morn_id}/complete", headers=drv_h)
            bad_post_comp = await client.post(f"/api/v1/trips/{t_morn_id}/resume", headers=drv_h)
            ctx.record(
                "Attendance lifecycle, idempotency, admin correction & trip completion",
                bad_drop.status_code == 409
                and board_1.status_code == 200
                and board_replay.status_code == 200
                and drop_ok.status_code == 200
                and corr_ok.status_code == 200
                and comp_morn.status_code == 200
                and bad_post_comp.status_code == 409,
            )

            # 11. Afternoon Trip Independence
            await client.post(f"/api/v1/trips/{t_aft_id}/start", headers=drv_h)
            aft_att = (await client.get(f"/api/v1/attendance/trips/{t_aft_id}", headers=drv_h)).json()
            abs_ok = await client.post("/api/v1/attendance/absent", headers=drv_h, json={"trip_id": t_aft_id, "student_id": st_id})
            await client.post(f"/api/v1/trips/{t_aft_id}/complete", headers=drv_h)
            ctx.record(
                "Afternoon trip independent stop & ABSENT attendance",
                len(aft_att) == 1 and aft_att[0]["stop_name"] == "E2E Afternoon Stop" and abs_ok.status_code == 200,
            )

        # 12. MongoDB Atlas Persistence & Index Verification
        await connect_to_mongo()
        db = get_database()
        persisted_trip = await db.trips.find_one({"_id": ObjectId(t_morn_id)})
        persisted_live = await db.vehicle_live_locations.find_one({"vehicle_id": ObjectId(veh_id)})
        persisted_gps = await db.gps_events.count_documents({"vehicle_id": ObjectId(veh_id)})
        persisted_gf = await db.geofence_events.count_documents({"trip_id": ObjectId(t_morn_id)})
        gps_idxs = await db.gps_events.index_information()
        await close_mongo_connection()
        ctx.record(
            "MongoDB Atlas persistence & TTL/2dsphere indexes",
            persisted_trip is not None
            and persisted_live is not None
            and persisted_gps >= 1
            and persisted_gf == 2
            and "idx_gps_events_ttl" in gps_idxs
            and "idx_gps_events_location" in gps_idxs,
            f"gps_events={persisted_gps}, geofence_events={persisted_gf}",
        )
    finally:
        await cleanup_created_records(ctx)

    passed = sum(1 for r in ctx.results if r.status == "PASS")
    failed = sum(1 for r in ctx.results if r.status == "FAIL")
    print(f"\n=== E2E SUMMARY: {passed}/{len(ctx.results)} PASSED, {failed} FAILED ===")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(run_e2e()))
