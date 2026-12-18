import pytest
from datetime import datetime, timedelta, timezone
from app.core.security import hash_password


@pytest.mark.asyncio
async def test_parent_transport_intention_calendar_requests_and_authorized_pickups(client, test_db):
    now = datetime.now(timezone.utc)
    today = now.date().isoformat()
    yesterday = (now.date() - timedelta(days=1)).isoformat()

    # Seed school + admin
    s_res = await test_db.schools.insert_one(
        {
            "name": "StageB School",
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
    await test_db.users.insert_one(
        {
            "school_id": s_res.inserted_id,
            "role": "SCHOOL_ADMIN",
            "full_name": "Admin B",
            "email": "admin_b@school.test",
            "password_hash": hash_password("AdminPass!123"),
            "account_status": "ACTIVE",
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )
    adm_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": "admin_b@school.test", "password": "AdminPass!123"},
    )
    h_adm = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}

    # Register student + parent via unified endpoint & activate parent
    reg = await client.post(
        "/api/v1/students/unified",
        json={
            "admission_number": "SB-101",
            "full_name": "Kabir Mehta",
            "class_name": "6",
            "division": "A",
            "residential_address": "10 Park Lane",
            "transportation_status": "REQUIRED",
            "parent_full_name": "Neha Mehta",
            "parent_mobile_number": "+919000111222",
        },
        headers=h_adm,
    )
    assert reg.status_code == 201
    st_id = reg.json()["student"]["id"]
    token = reg.json()["activation_token"]
    await client.post("/api/v1/auth/activate-parent", json={"token": token, "new_password": "ParentPass!123"})

    p_login = await client.post(
        "/api/v1/auth/login",
        json={"role": "PARENT", "identifier": "+919000111222", "password": "ParentPass!123"},
    )
    h_parent = {"Authorization": f"Bearer {p_login.json()['access_token']}"}

    # 1. Historical date intention rejected
    past_resp = await client.put(
        f"/api/v1/parent/children/{st_id}/intention",
        json={"date": yesterday, "intention": "NONE"},
        headers=h_parent,
    )
    assert past_resp.status_code == 400

    # 2. Today intention MORNING_ONLY accepted
    ok_resp = await client.put(
        f"/api/v1/parent/children/{st_id}/intention",
        json={"date": today, "intention": "MORNING_ONLY", "reason": "Doctor appointment"},
        headers=h_parent,
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["intention"] == "MORNING_ONLY"

    # 3. Calendar returns intention
    cal_resp = await client.get(f"/api/v1/parent/children/{st_id}/calendar?month={today[:7]}", headers=h_parent)
    assert cal_resp.status_code == 200
    assert len(cal_resp.json()["intentions"]) == 1

    # 4. Parent self-service request + Admin approval
    req_resp = await client.post(
        "/api/v1/parent/requests",
        json={
            "student_id": st_id,
            "request_type": "TEMP_DROP_CHANGE",
            "subject": "Drop at grandmother's stop",
            "details": "Please allow drop at Stop 2 on Friday.",
            "effective_date": today,
        },
        headers=h_parent,
    )
    assert req_resp.status_code == 201
    req_id = req_resp.json()["id"]

    adm_req = await client.put(
        f"/api/v1/admin/parent-requests/{req_id}",
        json={"status": "APPROVED", "admin_notes": "Approved for Friday"},
        headers=h_adm,
    )
    assert adm_req.status_code == 200
    assert adm_req.json()["status"] == "APPROVED"

    # 5. Authorized pickup registration + Admin approval
    pk_resp = await client.post(
        "/api/v1/parent/authorized-pickups",
        json={
            "student_id": st_id,
            "full_name": "Ramesh Mehta",
            "relationship": "Grandfather",
            "contact_number": "+919000333444",
            "is_permanent": True,
        },
        headers=h_parent,
    )
    assert pk_resp.status_code == 201
    pk_id = pk_resp.json()["id"]

    adm_pk = await client.put(
        f"/api/v1/admin/authorized-pickups/{pk_id}",
        json={"status": "APPROVED", "admin_notes": "ID verified"},
        headers=h_adm,
    )
    assert adm_pk.status_code == 200
    assert adm_pk.json()["status"] == "APPROVED"
