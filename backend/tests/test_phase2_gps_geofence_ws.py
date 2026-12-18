from datetime import datetime, timedelta, timezone
import pytest
from starlette.testclient import TestClient
from app.main import create_app
from tests.test_phase2_trips_attendance import _setup_school_entities


@pytest.mark.asyncio
async def test_gps_ingestion_hardware_auth_geofence_deviation_and_eta(client, test_db):
    s1 = await _setup_school_entities(client, test_db, "4")
    s2 = await _setup_school_entities(client, test_db, "5")

    # Register Hardware GPS device
    dev_res = await client.post(
        "/api/v1/gps/devices",
        headers=s1["admin_h"],
        json={"vehicle_id": s1["veh_id"], "device_identifier": "IMEI-P2-9001", "manufacturer": "Teltonika"},
    )
    assert dev_res.status_code == 201
    dev_id = dev_res.json()["id"]
    api_key = dev_res.json()["api_key_plaintext"]
    assert api_key

    # Unauthorized hardware device (bad key -> 401)
    bad_hw = await client.post(
        "/api/v1/gps/hardware/ingest",
        headers={"X-Device-Key": "wrong-key"},
        json={
            "device_identifier": "IMEI-P2-9001",
            "latitude": 28.61,
            "longitude": 77.21,
            "speed": 20.0,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert bad_hw.status_code == 401

    # Start Morning Trip
    t_id = (
        await client.post(
            "/api/v1/trips",
            headers=s1["admin_h"],
            json={
                "vehicle_id": s1["veh_id"],
                "driver_id": s1["drv_id"],
                "route_id": s1["mr_id"],
                "trip_type": "MORNING_PICKUP",
                "scheduled_date": "2026-12-18",
                "scheduled_start_time": "07:30",
            },
        )
    ).json()["id"]
    await client.post(f"/api/v1/trips/{t_id}/start", headers=s1["drv_h"])

    # Invalid coordinates -> 422
    bad_coords = await client.post(
        "/api/v1/gps/ingest",
        headers=s1["drv_h"],
        json={
            "vehicle_id": s1["veh_id"],
            "latitude": 99.0,
            "longitude": 77.21,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "source_type": "DRIVER_MOBILE",
        },
    )
    assert bad_coords.status_code == 422

    # Driver cannot submit GPS for another school's vehicle -> 403
    wrong_veh = await client.post(
        "/api/v1/gps/ingest",
        headers=s1["drv_h"],
        json={
            "vehicle_id": s2["veh_id"],
            "latitude": 28.61,
            "longitude": 77.21,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "source_type": "DRIVER_MOBILE",
        },
    )
    assert wrong_veh.status_code == 403

    # Stale GPS event (>300s old) -> 400
    stale_gps = await client.post(
        "/api/v1/gps/ingest",
        headers=s1["drv_h"],
        json={
            "vehicle_id": s1["veh_id"],
            "latitude": 28.61,
            "longitude": 77.21,
            "recorded_at": (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat(),
            "source_type": "DRIVER_MOBILE",
        },
    )
    assert stale_gps.status_code == 400

    # Valid Hardware GPS at Morning Stop A (28.61, 77.21) -> triggers STOP_ARRIVAL geofence!
    t0 = datetime.now(timezone.utc) - timedelta(seconds=20)
    hw_ok = await client.post(
        "/api/v1/gps/hardware/ingest",
        headers={"X-Device-Key": api_key},
        json={
            "device_identifier": "IMEI-P2-9001",
            "latitude": 28.61,
            "longitude": 77.21,
            "speed": 15.0,
            "accuracy": 10.0,
            "recorded_at": t0.isoformat(),
        },
    )
    assert hw_ok.status_code == 200

    # Duplicate timestamp -> 409
    hw_dup = await client.post(
        "/api/v1/gps/hardware/ingest",
        headers={"X-Device-Key": api_key},
        json={
            "device_identifier": "IMEI-P2-9001",
            "latitude": 28.61,
            "longitude": 77.21,
            "speed": 15.0,
            "recorded_at": t0.isoformat(),
        },
    )
    assert hw_dup.status_code == 409

    # Move outside geofence + hysteresis (approx 300m away) -> triggers STOP_DEPARTURE
    t1 = t0 + timedelta(seconds=5)
    await client.post(
        "/api/v1/gps/hardware/ingest",
        headers={"X-Device-Key": api_key},
        json={
            "device_identifier": "IMEI-P2-9001",
            "latitude": 28.613,
            "longitude": 77.213,
            "speed": 30.0,
            "accuracy": 10.0,
            "recorded_at": t1.isoformat(),
        },
    )
    gf_events = (await client.get(f"/api/v1/geofences/trips/{t_id}/events", headers=s1["admin_h"])).json()
    event_types = {e["event_type"] for e in gf_events}
    assert "STOP_ARRIVAL" in event_types
    assert "STOP_DEPARTURE" in event_types
    assert len(gf_events) == 2

    # Route deviation: 3 consecutive far-off readings (>250m) -> DEVIATED
    for idx in range(3):
        ti = t1 + timedelta(seconds=(idx + 1) * 3)
        await client.post(
            "/api/v1/gps/hardware/ingest",
            headers={"X-Device-Key": api_key},
            json={
                "device_identifier": "IMEI-P2-9001",
                "latitude": 28.65,
                "longitude": 77.25,
                "speed": 35.0,
                "accuracy": 10.0,
                "recorded_at": ti.isoformat(),
            },
        )
    trip_after_dev = (await client.get(f"/api/v1/trips/{t_id}", headers=s1["admin_h"])).json()
    assert trip_after_dev["deviation_status"] == "DEVIATED"

    # ETA & Live Fleet endpoints
    eta = (await client.get(f"/api/v1/monitoring/trips/{t_id}/eta", headers=s1["admin_h"])).json()
    assert eta["trip_id"] == t_id
    assert eta["eta_mode"] in ("LIVE_GPS", "ROUTING_PROVIDER", "APPROXIMATE_FALLBACK")

    fleet = (await client.get("/api/v1/monitoring/live-fleet", headers=s1["admin_h"])).json()
    assert len(fleet) == 1
    assert fleet[0]["deviation_status"] == "DEVIATED"

    # Deactivate hardware device -> subsequent ingest returns 403
    await client.patch(f"/api/v1/gps/devices/{dev_id}/status?status=INACTIVE", headers=s1["admin_h"])
    deact_hw = await client.post(
        "/api/v1/gps/hardware/ingest",
        headers={"X-Device-Key": api_key},
        json={
            "device_identifier": "IMEI-P2-9001",
            "latitude": 28.61,
            "longitude": 77.21,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert deact_hw.status_code == 403


@pytest.mark.asyncio
async def test_websocket_authentication_and_role_access(test_db):
    from starlette.websockets import WebSocketDisconnect
    from tests.test_phase1_full import seed_school_and_admin
    from app.core.security import create_access_token, hash_password
    from bson import ObjectId

    school_id, admin_id = await seed_school_and_admin(test_db, "WS School", "admin@ws.edu", "AdminPass123!")
    parent_u = await test_db.users.insert_one(
        {
            "school_id": ObjectId(school_id),
            "role": "PARENT",
            "full_name": "WS Parent",
            "mobile_number": "+919999999999",
            "password_hash": hash_password("Pass123!"),
            "account_status": "ACTIVE",
            "must_change_password": False,
        }
    )
    await test_db.parents.insert_one(
        {
            "user_id": parent_u.inserted_id,
            "school_id": ObjectId(school_id),
            "full_name": "WS Parent",
            "mobile_number": "+919999999999",
            "verified": True,
            "account_status": "ACTIVE",
            "linked_student_ids": [],
        }
    )

    admin_token = create_access_token(admin_id, "SCHOOL_ADMIN", school_id, False)
    parent_token = create_access_token(str(parent_u.inserted_id), "PARENT", school_id, False)

    app = create_app()
    sync_client = TestClient(app)

    # Admin connects & exchanges ping/pong
    with sync_client.websocket_connect(f"/api/v1/ws/tracking?token={admin_token}") as ws:
        ws.send_text("ping")
        assert ws.receive_json() == {"type": "pong"}

    # Admin connects using first-message auth (no token in URL)
    with sync_client.websocket_connect("/api/v1/ws/tracking") as ws:
        ws.send_json({"type": "auth", "token": admin_token})
        assert ws.receive_json() == {"type": "auth_ok"}
        ws.send_text("ping")
        assert ws.receive_json() == {"type": "pong"}

    # Parent connects in Phase 3 (scoped only to their linked children's vehicles)
    with sync_client.websocket_connect("/api/v1/ws/tracking") as ws_p:
        ws_p.send_json({"type": "auth", "token": parent_token})
        assert ws_p.receive_json() == {"type": "auth_ok"}
        ws_p.send_text("ping")
        assert ws_p.receive_json() == {"type": "pong"}

    # Invalid token is rejected
    with pytest.raises(WebSocketDisconnect) as exc2:
        with sync_client.websocket_connect("/api/v1/ws/tracking?token=bad.jwt.token"):
            pass
    assert exc2.value.code == 4001
