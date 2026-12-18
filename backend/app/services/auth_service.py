import hashlib
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
import jwt
from bson import ObjectId
from app.core.config import get_settings
from app.core.exceptions import (
    BadRequestException,
    ForbiddenException,
    TooManyRequestsException,
    UnauthorizedException,
)
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.database.mongodb import get_database
from app.integrations.cache.redis_client import cache_service
from app.models.enums import AccountStatus, UserRole
from app.schemas.auth import ActivationStatusOut, AuthResponse, ChangePasswordRequest, LoginRequest, UserMeOut
from app.services.audit_service import record_audit_log
from app.utils.phone import normalize_mobile


async def login_user(req: LoginRequest, client_ip: str) -> Tuple[AuthResponse, str]:
    settings = get_settings()
    identifier = req.identifier.strip()

    # Rate limit: 10 attempts per 5 minutes per IP + identifier
    rl_key = f"rl:login:{client_ip}:{req.role.value}:{identifier.lower()}"
    allowed = await cache_service.check_rate_limit(rl_key, max_attempts=10, window_seconds=300)
    if not allowed:
        await record_audit_log(
            action="LOGIN_RATE_LIMITED",
            entity_type="auth",
            metadata={"role": req.role.value, "identifier": identifier, "ip": client_ip},
        )
        raise TooManyRequestsException("Too many login attempts. Please wait 5 minutes and try again.")

    db = get_database()
    query: dict = {"role": req.role.value}
    if req.role == UserRole.SCHOOL_ADMIN:
        query["email"] = identifier.lower()
    elif req.role == UserRole.DRIVER:
        candidates = {identifier}
        try:
            candidates.add(normalize_mobile(identifier))
        except BadRequestException:
            pass
        query["mobile_number"] = {"$in": list(candidates)}
    elif req.role == UserRole.PARENT:
        if "@" in identifier:
            query["email"] = identifier.lower()
        else:
            candidates = {identifier}
            try:
                candidates.add(normalize_mobile(identifier))
            except BadRequestException:
                pass
            query["mobile_number"] = {"$in": list(candidates)}

    user = await db.users.find_one(query)
    if user and user.get("account_status") == AccountStatus.PENDING_ACTIVATION.value:
        raise ForbiddenException("Your account is pending activation. Please use your activation link to set your password.")

    if not user or not verify_password(req.password, user.get("password_hash", "")):
        await record_audit_log(
            action="LOGIN_FAILED",
            entity_type="auth",
            school_id=str(user["school_id"]) if user and user.get("school_id") else None,
            metadata={"role": req.role.value, "identifier": identifier, "ip": client_ip},
        )
        raise UnauthorizedException("Invalid credentials for the selected role")

    if user.get("account_status") != AccountStatus.ACTIVE.value:
        raise ForbiddenException("Your account is inactive or suspended. Contact school administration.")

    school_id = str(user["school_id"])
    school = await db.schools.find_one({"_id": user["school_id"]}, {"name": 1})
    school_name = school.get("name") if school else None
    must_change = bool(user.get("must_change_password", False))

    access_token = create_access_token(
        subject=str(user["_id"]),
        role=user["role"],
        school_id=school_id,
        must_change_password=must_change,
    )
    refresh_token, jti, family_id = create_refresh_token(
        subject=str(user["_id"]),
        role=user["role"],
        school_id=school_id,
    )

    await db.refresh_tokens.insert_one(
        {
            "jti": jti,
            "family_id": family_id,
            "user_id": user["_id"],
            "school_id": user["school_id"],
            "revoked": False,
            "created_at": datetime.now(timezone.utc),
            "expires_at": datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        }
    )

    await record_audit_log(
        action="LOGIN_SUCCESS",
        entity_type="auth",
        entity_id=str(user["_id"]),
        actor_id=str(user["_id"]),
        actor_role=user["role"],
        school_id=school_id,
        metadata={"ip": client_ip},
    )

    user_out = UserMeOut(
        id=str(user["_id"]),
        school_id=school_id,
        school_name=school_name,
        role=UserRole(user["role"]),
        full_name=user.get("full_name", ""),
        email=user.get("email"),
        mobile_number=user.get("mobile_number"),
        account_status=AccountStatus(user["account_status"]),
        must_change_password=must_change,
    )
    auth_resp = AuthResponse(
        access_token=access_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=user_out,
    )
    return auth_resp, refresh_token


async def refresh_access_token(refresh_token: Optional[str]) -> Tuple[AuthResponse, str]:
    if not refresh_token:
        raise UnauthorizedException("Refresh token missing")

    try:
        payload = decode_token(refresh_token)
    except jwt.ExpiredSignatureError:
        raise UnauthorizedException("Refresh token has expired")
    except jwt.PyJWTError:
        raise UnauthorizedException("Invalid refresh token")

    if payload.get("type") != "refresh":
        raise UnauthorizedException("Invalid token type")

    jti = payload.get("jti")
    family_id = payload.get("family_id")
    user_id = payload.get("sub")
    if not jti or not family_id or not user_id or not ObjectId.is_valid(user_id):
        raise UnauthorizedException("Malformed refresh token")

    db = get_database()
    token_doc = await db.refresh_tokens.find_one({"jti": jti})
    if not token_doc:
        raise UnauthorizedException("Refresh session not found")

    # Reuse detection: if token was already revoked, revoke entire family
    if token_doc.get("revoked"):
        await db.refresh_tokens.update_many(
            {"family_id": family_id},
            {"$set": {"revoked": True}},
        )
        raise UnauthorizedException("Refresh token reuse detected; session revoked")

    user = await db.users.find_one({"_id": ObjectId(user_id)})
    if not user or user.get("account_status") != AccountStatus.ACTIVE.value:
        raise ForbiddenException("Account is inactive or no longer exists")

    # Revoke old refresh token and issue rotated one
    await db.refresh_tokens.update_one({"jti": jti}, {"$set": {"revoked": True}})

    settings = get_settings()
    school_id = str(user["school_id"])
    school = await db.schools.find_one({"_id": user["school_id"]}, {"name": 1})
    school_name = school.get("name") if school else None
    must_change = bool(user.get("must_change_password", False))

    new_access = create_access_token(
        subject=str(user["_id"]),
        role=user["role"],
        school_id=school_id,
        must_change_password=must_change,
    )
    new_refresh, new_jti, _ = create_refresh_token(
        subject=str(user["_id"]),
        role=user["role"],
        school_id=school_id,
        family_id=family_id,
    )
    await db.refresh_tokens.insert_one(
        {
            "jti": new_jti,
            "family_id": family_id,
            "user_id": user["_id"],
            "school_id": user["school_id"],
            "revoked": False,
            "created_at": datetime.now(timezone.utc),
            "expires_at": datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        }
    )

    user_out = UserMeOut(
        id=str(user["_id"]),
        school_id=school_id,
        school_name=school_name,
        role=UserRole(user["role"]),
        full_name=user.get("full_name", ""),
        email=user.get("email"),
        mobile_number=user.get("mobile_number"),
        account_status=AccountStatus(user["account_status"]),
        must_change_password=must_change,
    )
    return (
        AuthResponse(
            access_token=new_access,
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            user=user_out,
        ),
        new_refresh,
    )


async def logout_user(refresh_token: Optional[str], current_user: Optional[UserMeOut] = None) -> None:
    db = get_database()
    if refresh_token:
        try:
            payload = decode_token(refresh_token)
            family_id = payload.get("family_id")
            if family_id:
                await db.refresh_tokens.update_many(
                    {"family_id": family_id},
                    {"$set": {"revoked": True}},
                )
        except jwt.PyJWTError:
            pass
    if current_user:
        await record_audit_log(
            action="LOGOUT",
            entity_type="auth",
            entity_id=current_user.id,
            actor_id=current_user.id,
            actor_role=current_user.role.value,
            school_id=current_user.school_id,
        )


async def change_password(user_id: str, req: ChangePasswordRequest) -> None:
    db = get_database()
    user = await db.users.find_one({"_id": ObjectId(user_id)})
    if not user:
        raise UnauthorizedException("User not found")

    if not verify_password(req.current_password, user.get("password_hash", "")):
        raise BadRequestException("Current password is incorrect")

    if req.current_password == req.new_password:
        raise BadRequestException("New password must be different from the current password")

    await db.users.update_one(
        {"_id": user["_id"]},
        {
            "$set": {
                "password_hash": hash_password(req.new_password),
                "must_change_password": False,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    # Revoke existing refresh sessions on password change
    await db.refresh_tokens.update_many(
        {"user_id": user["_id"]},
        {"$set": {"revoked": True}},
    )
    await record_audit_log(
        action="PASSWORD_CHANGED",
        entity_type="user",
        entity_id=user_id,
        actor_id=user_id,
        actor_role=user["role"],
        school_id=str(user["school_id"]),
    )


def _hash_activation_token(token: str) -> str:
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


async def get_activation_status(token: str) -> ActivationStatusOut:
    db = get_database()
    token_hash = _hash_activation_token(token)
    inv = await db.parent_invitations.find_one({"token_hash": token_hash})
    if not inv:
        return ActivationStatusOut(valid=False, reason="Invalid or expired activation link.")
    if inv.get("used_at") is not None:
        return ActivationStatusOut(valid=False, reason="This activation link has already been used.")
    expires_at = inv.get("expires_at")
    if expires_at:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at < datetime.now(timezone.utc):
            return ActivationStatusOut(valid=False, reason="This activation link has expired. Ask your school administrator for a new one.")

    parent = await db.parents.find_one({"_id": inv["parent_id"]})
    school = await db.schools.find_one({"_id": inv["school_id"]}, {"name": 1})
    return ActivationStatusOut(
        valid=True,
        full_name=parent.get("full_name") if parent else None,
        mobile_number=parent.get("mobile_number") if parent else None,
        school_name=school.get("name") if school else None,
        expires_at=expires_at.isoformat() if expires_at else None,
    )


async def activate_parent_account(token: str, new_password: str) -> None:
    db = get_database()
    now = datetime.now(timezone.utc)
    token_hash = _hash_activation_token(token)
    inv = await db.parent_invitations.find_one({"token_hash": token_hash})
    if not inv:
        raise BadRequestException("Invalid or expired activation token.")
    if inv.get("used_at") is not None:
        raise BadRequestException("This activation token has already been used.")
    expires_at = inv.get("expires_at")
    if expires_at:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at < now:
            raise BadRequestException("This activation token has expired. Request a new invitation from your school.")

    # Atomic single-use claim
    claimed = await db.parent_invitations.find_one_and_update(
        {"_id": inv["_id"], "used_at": None},
        {"$set": {"used_at": now}},
    )
    if not claimed:
        raise BadRequestException("This activation token has already been used.")

    await db.users.update_one(
        {"_id": inv["user_id"]},
        {
            "$set": {
                "password_hash": hash_password(new_password),
                "account_status": AccountStatus.ACTIVE.value,
                "must_change_password": False,
                "updated_at": now,
            }
        },
    )
    await db.parents.update_one(
        {"_id": inv["parent_id"]},
        {
            "$set": {
                "account_status": AccountStatus.ACTIVE.value,
                "verified": True,
                "updated_at": now,
            }
        },
    )
    await record_audit_log(
        action="PARENT_ACCOUNT_ACTIVATED",
        entity_type="parent",
        entity_id=str(inv["parent_id"]),
        actor_id=str(inv["user_id"]),
        actor_role=UserRole.PARENT.value,
        school_id=str(inv["school_id"]),
    )
