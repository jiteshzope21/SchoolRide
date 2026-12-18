import pytest
from datetime import datetime, timedelta, timezone
from app.core.security import hash_password


@pytest.mark.asyncio
async def test_recurring_trips_readiness_checklist_and_compliance_alerts(client, test_db):
    now = datetime.now(timezone.utc)
    today_dt = now.date()
    today_str = today_dt.isoformat()
    tomorrow_str = (today_dt + timedelta(days=1)).isoformat()
    day_names = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
    all_days = day_names

    s_res = await test_db.schools.insert_one(
        {
            "name": "StageD School",
            "address": "100 Main St",
            "contact_number": "+1-555-0100",
            "transport_contact": "+1-555-0199",
            "location": {"type": "Point", "coordinates": [77.209, 28.6139]},
            "academic_year": "2026-2027",
            "configuration": {},
            "created_at": now,
            "updated_at": now,
        }
    )
    sid = s_res.inserted_id
    await test_db.users.insert_one(
        {
            "school_id": sid,
            "role": "SCHOOL_ADMIN",
            "full_name": "Admin D",
            "email": "admin_d@school.test",
            "password_hash": hash_password("AdminPass!123"),
            "account_status": "ACTIVE",
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )
    adm_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": "admin_d@school.test", "password": "AdminPass!123"},
    )
    h_adm = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}

    # Create vehicle, driver, route+stop, student+allocation
    v_resp = await client.post(
        "/api/v1/vehicles",
        json={"registration_number": "MH-14-OP01", "vehicle_type": "BUS", "capacity": 20},
        headers=h_adm,
    )
    v_id = v_resp.json()["id"]

    d_resp = await client.post(
        "/api/v1/drivers",
        json={
            "full_name": "Driver D",
            "mobile_number": "+919666555444",
            "emergency_contact": "+919666555000",
            "license_number": "LIC-D-01",
            "license_expiry": (today_dt + timedelta(days=10)).isoformat(),
            "initial_password": "DriverPass!123",
        },
        headers=h_adm,
    )
    assert d_resp.status_code == 201, d_resp.text
    d_id = d_resp.json()["id"]
    await client.post(f"/api/v1/vehicles/{v_id}/assign-driver", json={"driver_id": d_id}, headers=h_adm)

    r_resp = await client.post(
        "/api/v1/routes",
        json={
            "route_name": "Morning D",
            "route_type": "MORNING_PICKUP",
            "starting_location_name": "Depot D",
            "starting_location": {"lat": 28.61, "lng": 77.20},
            "assigned_vehicle_id": v_id,
            "assigned_driver_id": d_id,
        },
        headers=h_adm,
    )
    assert r_resp.status_code == 201, r_resp.text
    r_id = r_resp.json()["id"]
    stop_resp = await client.post(
        f"/api/v1/routes/{r_id}/stops",
        json={"stop_name": "Stop D1", "address": "Stop Addr", "location": {"lat": 28.62, "lng": 77.21}},
        headers=h_adm,
    )
    assert stop_resp.status_code == 201, stop_resp.text
    stop_id = stop_resp.json()["stops"][0]["id"]

    st_resp = await client.post(
        "/api/v1/students/unified",
        json={
            "admission_number": "SD-101",
            "full_name": "Aryan D",
            "class_name": "7",
            "division": "A",
            "residential_address": "10 Main Rd",
            "transportation_status": "REQUIRED",
            "parent_full_name": "Parent D",
            "parent_mobile_number": "+919666000111",
            "auto_allocate": True,
            "vehicle_id": v_id,
            "morning_route_id": r_id,
            "morning_stop_id": stop_id,
        },
        headers=h_adm,
    )
    assert st_resp.status_code == 201
    assert st_resp.json()["allocation_created"] is True, st_resp.json()

    # 1. Vehicle compliance document & alerts
    doc_resp = await client.post(
        f"/api/v1/vehicles/{v_id}/documents",
        json={
            "doc_type": "INSURANCE",
            "document_number": "INS-9988",
            "expiry_date": (today_dt + timedelta(days=5)).isoformat(),
        },
        headers=h_adm,
    )
    assert doc_resp.status_code == 201
    assert doc_resp.json()["status"] == "EXPIRING_SOON"

    alerts = await client.get("/api/v1/vehicles/compliance/alerts", headers=h_adm)
    assert alerts.status_code == 200
    assert len(alerts.json()["expiring_vehicle_documents"]) == 1
    assert len(alerts.json()["expiring_driver_licenses"]) == 1

    # 2. Mark tomorrow as holiday, create recurring schedule, generate 2 days
    await test_db.school_calendar.insert_one(
        {"school_id": sid, "date": tomorrow_str, "title": "Holiday", "is_holiday": True}
    )
    sched = await client.post(
        "/api/v1/trips/schedules",
        json={
            "name": "Daily Morning Run",
            "trip_type": "MORNING_PICKUP",
            "vehicle_id": v_id,
            "driver_id": d_id,
            "route_id": r_id,
            "days_of_week": all_days,
            "scheduled_start_time": "07:30",
            "effective_from": today_str,
        },
        headers=h_adm,
    )
    assert sched.status_code == 201

    gen1 = await client.post(
        "/api/v1/trips/schedules/generate",
        json={"start_date": today_str, "days_ahead": 2},
        headers=h_adm,
    )
    assert gen1.status_code == 200
    assert gen1.json()["created_count"] == 1
    assert gen1.json()["skipped_holiday"] == 1

    # Re-running generate prevents duplicate trips
    gen2 = await client.post(
        "/api/v1/trips/schedules/generate",
        json={"start_date": today_str, "days_ahead": 2},
        headers=h_adm,
    )
    assert gen2.json()["created_count"] == 0
    assert gen2.json()["skipped_duplicate"] == 1

    # 3. Trip readiness & pre-trip checklist
    trips = await client.get("/api/v1/trips", headers=h_adm)
    trip_id = trips.json()["items"][0]["id"]

    rd = await client.get(f"/api/v1/trips/{trip_id}/readiness", headers=h_adm)
    assert rd.status_code == 200
    assert rd.json()["ready_to_start"] is True
    assert rd.json()["checklist_completed"] is False

    chk = await client.post(
        f"/api/v1/trips/{trip_id}/checklist",
        json={"brakes_ok": True, "lights_ok": True, "tires_ok": True, "first_aid_kit_ok": True, "fire_extinguisher_ok": True, "gps_device_ok": True},
        headers=h_adm,
    )
    assert chk.status_code == 200
    rd2 = await client.get(f"/api/v1/trips/{trip_id}/readiness", headers=h_adm)
    assert rd2.json()["checklist_completed"] is True

    # 4. Operations summary
    ops = await client.get("/api/v1/admin/operations-summary", headers=h_adm)
    assert ops.status_code == 200
    assert ops.json()["trips_scheduled_today"] >= 1
    assert ops.json()["expiring_documents_count"] == 2
