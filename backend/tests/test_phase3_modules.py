import asyncio
from datetime import datetime, timezone
import pytest
from bson import ObjectId
from starlette.testclient import TestClient
from app.core.security import create_access_token, hash_password
from app.main import create_app
from app.models.enums import NotificationType
from app.services.notification_service import create_notification
from tests.test_phase2_trips_attendance import _setup_school_entities


@pytest.mark.asyncio
async def test_module1_parent_live_tracking_and_isolation(client, test_db):
    s1 = await _setup_school_entities(client, test_db, "p3a")
    s2 = await _setup_school_entities(client, test_db, "p3b")

    # Create Parent 1 linked to s1 student, and Parent 2 (unlinked to s1 student)
    p1 = (
        await client.post(
            "/api/v1/parents",
            headers=s1["admin_h"],
            json={
                "full_name": "Parent One",
                "mobile_number": "+919800030001",
                "initial_password": "ParentInit123!",
                "linked_student_ids": [s1["st_id"]],
            },
        )
    ).json()
    p1_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "PARENT", "identifier": "+919800030001", "password": "ParentInit123!"},
    )
    await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {p1_login.json()['access_token']}"},
        json={"current_password": "ParentInit123!", "new_password": "ParentStrong123!"},
    )
    p1_token = (
        await client.post(
            "/api/v1/auth/login",
            json={"role": "PARENT", "identifier": "+919800030001", "password": "ParentStrong123!"},
        )
    ).json()["access_token"]
    p1_h = {"Authorization": f"Bearer {p1_token}"}

    # Start trip & send GPS + mark student boarded
    t_id = (
        await client.post(
            "/api/v1/trips",
            headers=s1["admin_h"],
            json={
                "vehicle_id": s1["veh_id"],
                "driver_id": s1["drv_id"],
                "route_id": s1["mr_id"],
                "trip_type": "MORNING_PICKUP",
                "scheduled_date": datetime.now(timezone.utc).date().isoformat(),
                "scheduled_start_time": "07:30",
            },
        )
    ).json()["id"]
    await client.post(f"/api/v1/trips/{t_id}/start", headers=s1["drv_h"])
    await client.post(
        "/api/v1/gps/ingest",
        headers=s1["drv_h"],
        json={
            "vehicle_id": s1["veh_id"],
            "trip_id": t_id,
            "latitude": 28.605,
            "longitude": 77.205,
            "speed": 22.0,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "source_type": "DRIVER_MOBILE",
        },
    )
    await client.post("/api/v1/attendance/board", headers=s1["drv_h"], json={"trip_id": t_id, "student_id": s1["st_id"]})

    # Parent 1 live tracking returns live_location, active_trip, eta, and BOARDED attendance
    live_res = await client.get(f"/api/v1/parent/children/{s1['st_id']}/live-tracking", headers=p1_h)
    assert live_res.status_code == 200
    tr = live_res.json()["transport"]
    assert tr["active_trip"]["status"] == "IN_PROGRESS"
    assert tr["live_location"]["latitude"] == 28.605
    assert tr["attendance"]["status"] == "BOARDED"
    assert tr["eta"] is not None

    # Parent 1 CANNOT access School 2's student
    forbidden = await client.get(f"/api/v1/parent/children/{s2['st_id']}/live-tracking", headers=p1_h)
    assert forbidden.status_code == 403


@pytest.mark.asyncio
async def test_module2_notifications_and_deduplication(client, test_db):
    s1 = await _setup_school_entities(client, test_db, "p3n")
    await client.post(
        "/api/v1/parents",
        headers=s1["admin_h"],
        json={
            "full_name": "Notif Parent",
            "mobile_number": "+919800030002",
            "initial_password": "ParentInit123!",
            "linked_student_ids": [s1["st_id"]],
        },
    )
    p_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "PARENT", "identifier": "+919800030002", "password": "ParentInit123!"},
    )
    await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {p_login.json()['access_token']}"},
        json={"current_password": "ParentInit123!", "new_password": "ParentStrong123!"},
    )
    p_login2 = await client.post(
        "/api/v1/auth/login",
        json={"role": "PARENT", "identifier": "+919800030002", "password": "ParentStrong123!"},
    )
    p_h = {"Authorization": f"Bearer {p_login2.json()['access_token']}"}
    p_uid = ObjectId(p_login2.json()["user"]["id"])
    sid = ObjectId(s1["school_id"])

    # Deduplication test
    n1 = await create_notification(
        test_db, sid, p_uid, NotificationType.BUS_APPROACHING, "Bus Approaching", "Arriving soon", dedup_key="dedup:test:1"
    )
    n2 = await create_notification(
        test_db, sid, p_uid, NotificationType.BUS_APPROACHING, "Bus Approaching", "Duplicate", dedup_key="dedup:test:1"
    )
    assert n1 is not None and n2 is None

    unread = await client.get("/api/v1/notifications/unread-count", headers=p_h)
    assert unread.json()["unread_count"] == 1

    mark = await client.post(f"/api/v1/notifications/{n1.id}/read", headers=p_h)
    assert mark.status_code == 200
    assert mark.json()["is_read"] is True

    # Preferences update
    pref_res = await client.put("/api/v1/notifications/preferences", headers=p_h, json={"muted_types": ["TRIP_SCHEDULED"]})
    assert pref_res.status_code == 200
    assert "TRIP_SCHEDULED" in pref_res.json()["muted_types"]


@pytest.mark.asyncio
async def test_module3_emergency_sos_parent_concern_and_module4_reports(client, test_db):
    s1 = await _setup_school_entities(client, test_db, "p3e")
    await client.post(
        "/api/v1/parents",
        headers=s1["admin_h"],
        json={
            "full_name": "Emg Parent",
            "mobile_number": "+919800030003",
            "initial_password": "ParentInit123!",
            "linked_student_ids": [s1["st_id"]],
        },
    )
    p_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "PARENT", "identifier": "+919800030003", "password": "ParentInit123!"},
    )
    await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {p_login.json()['access_token']}"},
        json={"current_password": "ParentInit123!", "new_password": "ParentStrong123!"},
    )
    p_h = {
        "Authorization": f"Bearer {(await client.post('/api/v1/auth/login', json={'role': 'PARENT', 'identifier': '+919800030003', 'password': 'ParentStrong123!'})).json()['access_token']}"
    }

    t_id = (
        await client.post(
            "/api/v1/trips",
            headers=s1["admin_h"],
            json={
                "vehicle_id": s1["veh_id"],
                "driver_id": s1["drv_id"],
                "route_id": s1["mr_id"],
                "trip_type": "MORNING_PICKUP",
                "scheduled_date": datetime.now(timezone.utc).date().isoformat(),
                "scheduled_start_time": "07:30",
            },
        )
    ).json()["id"]
    await client.post(f"/api/v1/trips/{t_id}/start", headers=s1["drv_h"])

    # Driver raises SOS (even without GPS yet -> handles unavailable GPS)
    sos_res = await client.post(
        "/api/v1/emergencies/sos",
        headers=s1["drv_h"],
        json={"trip_id": t_id, "category": "BREAKDOWN", "description": "Flat tire"},
    )
    assert sos_res.status_code == 201
    sos_id = sos_res.json()["id"]

    # Duplicate SOS within 60s rejected (409)
    dup_sos = await client.post(
        "/api/v1/emergencies/sos",
        headers=s1["drv_h"],
        json={"trip_id": t_id, "category": "BREAKDOWN"},
    )
    assert dup_sos.status_code == 409

    # Parent submits concern for linked child
    con_res = await client.post(
        "/api/v1/emergencies/concern",
        headers=p_h,
        json={"student_id": s1["st_id"], "category": "DELAY_CONCERN", "description": "Bus delayed 15m"},
    )
    assert con_res.status_code == 201

    # Admin acknowledges & resolves SOS
    ack = await client.put(
        f"/api/v1/emergencies/{sos_id}",
        headers=s1["admin_h"],
        json={"status": "RESOLVED", "investigation_note": "Spare bus dispatched", "resolution_notes": "Resolved safely"},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "RESOLVED"

    # Module 4: Analytics & CSV Export (Admin only)
    ov = await client.get("/api/v1/reports/overview", headers=s1["admin_h"])
    assert ov.status_code == 200
    assert ov.json()["emergencies"]["resolved"] == 1

    csv_res = await client.get("/api/v1/reports/export.csv?report_type=incidents", headers=s1["admin_h"])
    assert csv_res.status_code == 200
    assert "BREAKDOWN" in csv_res.text

    # Parent cannot access admin analytics
    assert (await client.get("/api/v1/reports/overview", headers=p_h)).status_code == 403
