from datetime import datetime, timedelta, timezone
import jwt
import pytest
from app.core.config import get_settings
from app.core.security import hash_password
from tests.test_phase1_full import seed_school_and_admin


@pytest.mark.asyncio
async def test_auth_invalid_credentials_and_wrong_role(client, test_db):
    await seed_school_and_admin(test_db, "Auth School", "admin@auth.edu", "StrongPass123!")

    # Wrong password
    r1 = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": "admin@auth.edu", "password": "WrongPassword!"},
    )
    assert r1.status_code == 401

    # Wrong role
    r2 = await client.post(
        "/api/v1/auth/login",
        json={"role": "DRIVER", "identifier": "admin@auth.edu", "password": "StrongPass123!"},
    )
    assert r2.status_code == 401


@pytest.mark.asyncio
async def test_expired_jwt_rejected(client, test_db):
    school_id, user_id = await seed_school_and_admin(test_db, "Exp School", "admin@exp.edu", "StrongPass123!")
    settings = get_settings()
    expired_payload = {
        "sub": user_id,
        "role": "SCHOOL_ADMIN",
        "school_id": school_id,
        "must_change_password": False,
        "type": "access",
        "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
    }
    expired_token = jwt.encode(expired_payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    res = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_refresh_rotation_reuse_detection_and_logout(client, test_db):
    await seed_school_and_admin(test_db, "Rot School", "admin@rot.edu", "StrongPass123!")
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": "admin@rot.edu", "password": "StrongPass123!"},
    )
    assert login_res.status_code == 200
    old_cookie = login_res.cookies.get("schoolride_refresh_token")
    assert old_cookie

    # First refresh succeeds and rotates token
    ref1 = await client.post("/api/v1/auth/refresh", cookies={"schoolride_refresh_token": old_cookie})
    assert ref1.status_code == 200
    new_cookie = ref1.cookies.get("schoolride_refresh_token")
    assert new_cookie and new_cookie != old_cookie

    # Reusing the old rotated token triggers reuse detection & revokes the family
    reuse_res = await client.post("/api/v1/auth/refresh", cookies={"schoolride_refresh_token": old_cookie})
    assert reuse_res.status_code == 401

    # Even the newer token in the compromised family is now revoked
    post_reuse = await client.post("/api/v1/auth/refresh", cookies={"schoolride_refresh_token": new_cookie})
    assert post_reuse.status_code == 401

    # Re-login and test explicit logout
    login2 = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": "admin@rot.edu", "password": "StrongPass123!"},
    )
    token2 = login2.json()["access_token"]
    cookie2 = login2.cookies.get("schoolride_refresh_token")
    logout_res = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {token2}"},
        cookies={"schoolride_refresh_token": cookie2},
    )
    assert logout_res.status_code == 200
    after_logout = await client.post("/api/v1/auth/refresh", cookies={"schoolride_refresh_token": cookie2})
    assert after_logout.status_code == 401


@pytest.mark.asyncio
async def test_no_plaintext_passwords_or_hashes_in_responses_or_audit_logs(client, test_db):
    await seed_school_and_admin(test_db, "Sec School", "admin@sec.edu", "StrongPass123!")
    login_res = await client.post(
        "/api/v1/auth/login",
        json={"role": "SCHOOL_ADMIN", "identifier": "admin@sec.edu", "password": "StrongPass123!"},
    )
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

    p_res = await client.post(
        "/api/v1/parents",
        headers=headers,
        json={
            "full_name": "Secret Parent",
            "mobile_number": "+919800000077",
            "initial_password": "VerySecretInitPassword!",
        },
    )
    assert p_res.status_code == 201
    assert "password" not in p_res.text.lower() or "must_change_password" in p_res.text.lower()
    assert "VerySecretInitPassword!" not in p_res.text
    assert "password_hash" not in p_res.text

    logs = await client.get("/api/v1/admin/audit-logs", headers=headers)
    assert logs.status_code == 200
    assert "VerySecretInitPassword!" not in logs.text
    assert "StrongPass123!" not in logs.text
