import pytest
from datetime import datetime, timedelta, timezone
from app.core.security import hash_password


@pytest.mark.asyncio
async def test_emergency_depot_sos_escalation_and_detail(client, test_db):
    now = datetime.now(timezone.utc)
    s_res = await test_db.schools.insert_one(
        {
            "name": "StageC School",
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
            "full_name": "Admin C",
            "email": "admin_c@school.test",
            "password_hash": hash_password("AdminPass!123"),
            "account_status": "ACTIVE",
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )
    d_user = await test_db.users.insert_one(
        {
            "school_id": sid,
            "role": "DRIVER",
            "full_name": "Driver C",
            "mobile_number": "+919777888999",
            "password_hash": hash_password("DriverPass!123"),
            "account_status": "ACTIVE",
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )
    v_res = await test_db.vehicles.insert_one(
        {
            "school_id": sid,
            "registration_number": "MH-12-SOS1",
            "vehicle_type": "BUS",
            "capacity": 30,
            "operational_status": "ACTIVE",
            "created_at": now,
            "updated_at": now,
        }
    )
    await test_db.drivers.insert_one(
        {
            "school_id": sid,
            "user_id": d_user.inserted_id,
            "full_name": "Driver C",
            "mobile_number": "+919777888999",
            "license_number": "LIC-SOS-1",
            "assigned_vehicle_id": v_res.inserted_id,
            "availability_status": "ASSIGNED",
            "account_status": "ACTIVE",
            "created_at": now,
            "updated_at": now,
        }
    )

    drv_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "DRIVER", "identifier": "+919777888999", "password": "DriverPass!123"},
    )
    h_drv = {"Authorization": f"Bearer {drv_login.json()['access_token']}"}
    adm_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": "admin_c@school.test", "password": "AdminPass!123"},
    )
    h_adm = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}

    # 1. Driver raises SOS without active trip or GPS (e.g. depot breakdown)
    sos_resp = await client.post(
        "/api/v1/emergencies/sos",
        json={"category": "BREAKDOWN", "severity": "HIGH", "description": "Engine failed at depot"},
        headers=h_drv,
    )
    assert sos_resp.status_code == 201, sos_resp.text
    em_id = sos_resp.json()["id"]
    assert sos_resp.json()["vehicle_registration"] == "MH-12-SOS1"
    assert sos_resp.json()["last_known_location"] is None

    # 2. Detail endpoint works for driver and admin
    det = await client.get(f"/api/v1/emergencies/{em_id}", headers=h_drv)
    assert det.status_code == 200
    assert det.json()["id"] == em_id

    # 3. Backdate incident >5 minutes and verify admin listing triggers auto-escalation
    from bson import ObjectId
    await test_db.emergency_events.update_one(
        {"_id": ObjectId(em_id)},
        {"$set": {"created_at": now - timedelta(minutes=7)}},
    )
    list_resp = await client.get("/api/v1/emergencies", headers=h_adm)
    assert list_resp.status_code == 200
    item = list_resp.json()["items"][0]
    assert item["escalated"] is True
    assert len(item["notes_history"]) >= 1

    # 4. Responders list & assign responder
    resp_list = await client.get("/api/v1/emergencies/responders/list", headers=h_adm)
    assert resp_list.status_code == 200
    admin_id = resp_list.json()[0]["id"]
    upd = await client.put(
        f"/api/v1/emergencies/{em_id}",
        json={"status": "ACKNOWLEDGED", "assigned_admin_id": admin_id, "resolution_notes": "Backup bus dispatched"},
        headers=h_adm,
    )
    assert upd.status_code == 200
    assert upd.json()["assigned_admin_name"] == "Admin C"
    assert upd.json()["status"] == "ACKNOWLEDGED"
