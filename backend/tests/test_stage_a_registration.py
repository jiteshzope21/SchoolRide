import pytest
from datetime import datetime, timezone
from app.core.security import hash_password


async def _seed_admin(db, school_name="StageA School", email="admin_a@school.test"):
    now = datetime.now(timezone.utc)
    s_res = await db.schools.insert_one(
        {
            "name": school_name,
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
    await db.users.insert_one(
        {
            "school_id": s_res.inserted_id,
            "role": "SCHOOL_ADMIN",
            "full_name": "Admin A",
            "email": email,
            "mobile_number": None,
            "password_hash": hash_password("AdminPass!123"),
            "account_status": "ACTIVE",
            "must_change_password": False,
            "created_at": now,
            "updated_at": now,
        }
    )
    return s_res.inserted_id


async def _login_headers(client, email="admin_a@school.test"):
    r = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": email, "password": "AdminPass!123"},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.mark.asyncio
async def test_unified_registration_parent_reuse_activation_and_isolation(client, test_db):
    await _seed_admin(test_db, "School One", "admin1@school.test")
    await _seed_admin(test_db, "School Two", "admin2@school.test")
    h1 = await _login_headers(client, "admin1@school.test")
    h2 = await _login_headers(client, "admin2@school.test")

    # 1. Unified registration of Child 1 -> creates invited parent + activation token
    resp1 = await client.post(
        "/api/v1/students/unified",
        json={
            "admission_number": "U-101",
            "full_name": "Rahul Sharma",
            "class_name": "5",
            "division": "A",
            "residential_address": "12 Oak Avenue",
            "transportation_status": "NOT_REQUIRED",
            "parent_full_name": "Priya Sharma",
            "parent_mobile_number": "+91 98765-43210",
            "parent_email": "priya.sharma@example.com",
            "parent_relationship": "Mother",
        },
        headers=h1,
    )
    assert resp1.status_code == 201, resp1.text
    d1 = resp1.json()
    assert d1["parent_action"] == "CREATED_INVITED"
    assert d1["parent"]["account_status"] == "PENDING_ACTIVATION"
    assert d1["activation_token"]
    token = d1["activation_token"]
    parent_id = d1["parent"]["id"]

    # Pending parent cannot log in before activation
    login_pending = await client.post(
        "/api/v1/auth/login",
        json={"role": "PARENT", "identifier": "+919876543210", "password": "SomePassword123!"},
    )
    assert login_pending.status_code == 403

    # 2. Conflict check when different parent name uses same mobile without confirm_name_mismatch
    resp_conflict = await client.post(
        "/api/v1/students/unified",
        json={
            "admission_number": "U-102",
            "full_name": "Ananya Sharma",
            "class_name": "3",
            "division": "B",
            "residential_address": "12 Oak Avenue",
            "transportation_status": "NOT_REQUIRED",
            "parent_full_name": "Different Name",
            "parent_mobile_number": "+919876543210",
        },
        headers=h1,
    )
    assert resp_conflict.status_code == 409

    # 3. Second child with matching parent name & formatted mobile reuses existing parent
    resp2 = await client.post(
        "/api/v1/students/unified",
        json={
            "admission_number": "U-102",
            "full_name": "Ananya Sharma",
            "class_name": "3",
            "division": "B",
            "residential_address": "12 Oak Avenue",
            "transportation_status": "NOT_REQUIRED",
            "parent_full_name": "Priya Sharma",
            "parent_mobile_number": "+919876543210",
        },
        headers=h1,
    )
    assert resp2.status_code == 201, resp2.text
    d2 = resp2.json()
    assert d2["parent_action"] == "REUSED_EXISTING"
    assert d2["parent"]["id"] == parent_id
    assert len(d2["parent"]["linked_student_ids"]) == 2

    # 4. Cross-school isolation: School 2 registering same mobile creates a separate parent
    resp_s2 = await client.post(
        "/api/v1/students/unified",
        json={
            "admission_number": "S2-101",
            "full_name": "Other Child",
            "class_name": "4",
            "division": "A",
            "residential_address": "99 Elm St",
            "transportation_status": "NOT_REQUIRED",
            "parent_full_name": "Priya Sharma",
            "parent_mobile_number": "+919876543210",
        },
        headers=h2,
    )
    assert resp_s2.status_code == 201, resp_s2.text
    assert resp_s2.json()["parent_action"] == "CREATED_INVITED"
    assert resp_s2.json()["parent"]["id"] != parent_id

    # 5. Activation status & single-use activation
    st_resp = await client.get(f"/api/v1/auth/activation-status?token={token}")
    assert st_resp.status_code == 200
    assert st_resp.json()["valid"] is True
    assert st_resp.json()["full_name"] == "Priya Sharma"

    act_resp = await client.post(
        "/api/v1/auth/activate-parent",
        json={"token": token, "new_password": "ParentStrongPass!99"},
    )
    assert act_resp.status_code == 200

    # Reuse of same token must fail
    act_reuse = await client.post(
        "/api/v1/auth/activate-parent",
        json={"token": token, "new_password": "AnotherPassword!99"},
    )
    assert act_reuse.status_code == 400

    # Activated parent can log in with normalized mobile and see both children
    login_ok = await client.post(
        "/api/v1/auth/login",
        json={"role": "PARENT", "identifier": "+91 98765-43210", "password": "ParentStrongPass!99"},
    )
    assert login_ok.status_code == 200
    p_headers = {"Authorization": f"Bearer {login_ok.json()['access_token']}"}
    children_resp = await client.get("/api/v1/parent/my-children", headers=p_headers)
    assert children_resp.status_code == 200
    assert len(children_resp.json()["items"]) == 2


@pytest.mark.asyncio
async def test_bulk_student_import_preview_and_confirm(client, test_db):
    await _seed_admin(test_db, "Bulk School", "admin_bulk@school.test")
    h = await _login_headers(client, "admin_bulk@school.test")

    csv_body = (
        "admission_number,full_name,class_name,division,residential_address,"
        "transportation_status,parent_full_name,parent_mobile_number,parent_email,parent_relationship\n"
        "BLK-1,Rohan Verma,4,A,45 Pine Road,REQUIRED,Meera Verma,+919111222333,meera@example.com,Mother\n"
        "BLK-2,Sia Verma,2,C,45 Pine Road,NOT_REQUIRED,Meera Verma,+919111222333,meera@example.com,Mother\n"
        "BLK-2,Dup Row,2,C,45 Pine Road,REQUIRED,Test,123,bad,Parent\n"
    )
    prev = await client.post(
        "/api/v1/students/bulk-import/preview",
        files={"file": ("students.csv", csv_body.encode("utf-8"), "text/csv")},
        headers=h,
    )
    assert prev.status_code == 200, prev.text
    pdata = prev.json()
    assert pdata["total_rows"] == 3
    assert pdata["valid_count"] == 2
    assert pdata["invalid_count"] == 1

    valid_rows = [
        {
            "admission_number": r["admission_number"],
            "full_name": r["full_name"],
            "class_name": r["class_name"],
            "division": r["division"],
            "residential_address": r["residential_address"],
            "transportation_status": r["transportation_status"],
            "parent_full_name": r["parent_full_name"],
            "parent_mobile_number": r["parent_mobile_number"],
            "parent_email": r["parent_email"],
            "parent_relationship": r["parent_relationship"],
        }
        for r in pdata["rows"]
        if r["valid"]
    ]
    conf = await client.post(
        "/api/v1/students/bulk-import/confirm",
        json={"rows": valid_rows},
        headers=h,
    )
    assert conf.status_code == 200, conf.text
    cdata = conf.json()
    assert cdata["imported_count"] == 2
    assert cdata["new_parents_created"] == 1
    assert cdata["existing_parents_reused"] == 1
