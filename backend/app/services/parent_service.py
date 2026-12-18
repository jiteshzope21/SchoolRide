import hashlib
import math
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
from bson import ObjectId
from pymongo.errors import DuplicateKeyError
from app.core.config import get_settings
from app.core.exceptions import BadRequestException, ConflictException, NotFoundException
from app.core.security import hash_password
from app.database.mongodb import get_database
from app.models.enums import AccountStatus, UserRole
from app.schemas.auth import UserMeOut
from app.schemas.common import PaginatedResponse
from app.schemas.parent import LinkStudentsRequest, ParentCreate, ParentInviteOut, ParentOut, ParentUpdate
from app.services.audit_service import record_audit_log
from app.utils.phone import normalize_mobile


async def _hydrate_parent(db, doc: dict) -> ParentOut:
    user = await db.users.find_one({"_id": doc["user_id"]}, {"must_change_password": 1, "account_status": 1})
    student_ids = [str(sid) for sid in doc.get("linked_student_ids", [])]
    students_summary = []
    if student_ids:
        cursor = db.students.find({"_id": {"$in": [ObjectId(s) for s in student_ids]}})
        async for st in cursor:
            students_summary.append(
                {
                    "id": str(st["_id"]),
                    "admission_number": st.get("admission_number"),
                    "full_name": st.get("full_name"),
                    "class_name": st.get("class_name"),
                    "division": st.get("division"),
                }
            )
    acc_status = AccountStatus(doc.get("account_status", "ACTIVE"))
    invitation_status = "PENDING" if acc_status == AccountStatus.PENDING_ACTIVATION else "ACTIVE"
    return ParentOut(
        id=str(doc["_id"]),
        user_id=str(doc["user_id"]),
        school_id=str(doc["school_id"]),
        full_name=doc["full_name"],
        mobile_number=doc["mobile_number"],
        email=doc.get("email"),
        relationship=doc.get("relationship"),
        secondary_guardian_contact=doc.get("secondary_guardian_contact"),
        emergency_contact=doc.get("emergency_contact"),
        verified=bool(doc.get("verified", True)),
        account_status=acc_status,
        must_change_password=bool(user.get("must_change_password", False)) if user else False,
        invitation_status=invitation_status,
        linked_student_ids=student_ids,
        linked_students_summary=students_summary,
        created_at=doc.get("created_at"),
    )


async def list_parents(
    school_id: str,
    page: int = 1,
    page_size: int = 20,
    search: Optional[str] = None,
) -> PaginatedResponse[ParentOut]:
    db = get_database()
    sid = ObjectId(school_id)
    query: dict = {"school_id": sid}
    if search:
        query["$or"] = [
            {"full_name": {"$regex": search, "$options": "i"}},
            {"mobile_number": {"$regex": search, "$options": "i"}},
            {"email": {"$regex": search, "$options": "i"}},
        ]
    total = await db.parents.count_documents(query)
    skip = (page - 1) * page_size
    cursor = db.parents.find(query).sort("created_at", -1).skip(skip).limit(page_size)
    items = [await _hydrate_parent(db, doc) async for doc in cursor]
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


async def get_parent(school_id: str, parent_id: str) -> ParentOut:
    if not ObjectId.is_valid(parent_id):
        raise BadRequestException("Invalid parent ID")
    db = get_database()
    doc = await db.parents.find_one({"_id": ObjectId(parent_id), "school_id": ObjectId(school_id)})
    if not doc:
        raise NotFoundException("Parent not found")
    return await _hydrate_parent(db, doc)


async def create_parent(school_id: str, payload: ParentCreate, actor: UserMeOut) -> ParentOut:
    db = get_database()
    sid = ObjectId(school_id)
    now = datetime.now(timezone.utc)

    student_oids = []
    for st_id in payload.linked_student_ids:
        if not ObjectId.is_valid(st_id):
            raise BadRequestException(f"Invalid student ID: {st_id}")
        st = await db.students.find_one({"_id": ObjectId(st_id), "school_id": sid})
        if not st:
            raise BadRequestException(f"Student not found in this school: {st_id}")
        student_oids.append(ObjectId(st_id))

    user_doc = {
        "school_id": sid,
        "role": UserRole.PARENT.value,
        "full_name": payload.full_name.strip(),
        "email": payload.email.lower().strip() if payload.email else None,
        "mobile_number": payload.mobile_number.strip(),
        "password_hash": hash_password(payload.initial_password),
        "account_status": AccountStatus.ACTIVE.value,
        "must_change_password": True,
        "created_at": now,
        "updated_at": now,
    }
    try:
        user_res = await db.users.insert_one(user_doc)
    except DuplicateKeyError:
        raise ConflictException("A parent account with this email or mobile number already exists")

    parent_doc = {
        "user_id": user_res.inserted_id,
        "school_id": sid,
        "full_name": payload.full_name.strip(),
        "mobile_number": payload.mobile_number.strip(),
        "email": payload.email.lower().strip() if payload.email else None,
        "verified": payload.verified,
        "account_status": AccountStatus.ACTIVE.value,
        "linked_student_ids": student_oids,
        "created_at": now,
        "updated_at": now,
    }
    parent_res = await db.parents.insert_one(parent_doc)
    parent_oid = parent_res.inserted_id

    if student_oids:
        await db.students.update_many(
            {"_id": {"$in": student_oids}, "school_id": sid},
            {"$addToSet": {"parent_ids": parent_oid}},
        )

    await record_audit_log(
        action="PARENT_CREATED",
        entity_type="parent",
        entity_id=str(parent_oid),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"full_name": parent_doc["full_name"], "linked_students": len(student_oids)},
    )
    created = await db.parents.find_one({"_id": parent_oid})
    return await _hydrate_parent(db, created)


async def update_parent(school_id: str, parent_id: str, payload: ParentUpdate, actor: UserMeOut) -> ParentOut:
    if not ObjectId.is_valid(parent_id):
        raise BadRequestException("Invalid parent ID")
    db = get_database()
    sid = ObjectId(school_id)
    p_oid = ObjectId(parent_id)
    existing = await db.parents.find_one({"_id": p_oid, "school_id": sid})
    if not existing:
        raise NotFoundException("Parent not found")

    now = datetime.now(timezone.utc)
    p_updates: dict = {"updated_at": now}
    u_updates: dict = {"updated_at": now}

    if payload.full_name is not None:
        p_updates["full_name"] = payload.full_name.strip()
        u_updates["full_name"] = payload.full_name.strip()
    if payload.mobile_number is not None:
        norm_mob = normalize_mobile(payload.mobile_number)
        p_updates["mobile_number"] = norm_mob
        u_updates["mobile_number"] = norm_mob
    if payload.email is not None:
        p_updates["email"] = payload.email.lower().strip()
        u_updates["email"] = payload.email.lower().strip()
    if payload.relationship is not None:
        p_updates["relationship"] = payload.relationship.strip()
    if payload.secondary_guardian_contact is not None:
        p_updates["secondary_guardian_contact"] = payload.secondary_guardian_contact.strip() or None
    if payload.emergency_contact is not None:
        p_updates["emergency_contact"] = payload.emergency_contact.strip() or None
    if payload.verified is not None:
        p_updates["verified"] = payload.verified
    if payload.account_status is not None:
        p_updates["account_status"] = payload.account_status.value
        u_updates["account_status"] = payload.account_status.value

    try:
        await db.users.update_one({"_id": existing["user_id"]}, {"$set": u_updates})
        await db.parents.update_one({"_id": p_oid, "school_id": sid}, {"$set": p_updates})
    except DuplicateKeyError:
        raise ConflictException("Another account already uses that email or mobile number")

    await record_audit_log(
        action="PARENT_UPDATED",
        entity_type="parent",
        entity_id=parent_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"updated_fields": list(p_updates.keys())},
    )
    updated = await db.parents.find_one({"_id": p_oid})
    return await _hydrate_parent(db, updated)


async def link_parent_students(
    school_id: str, parent_id: str, payload: LinkStudentsRequest, actor: UserMeOut
) -> ParentOut:
    if not ObjectId.is_valid(parent_id):
        raise BadRequestException("Invalid parent ID")
    db = get_database()
    sid = ObjectId(school_id)
    p_oid = ObjectId(parent_id)
    existing = await db.parents.find_one({"_id": p_oid, "school_id": sid})
    if not existing:
        raise NotFoundException("Parent not found")

    target_oids = []
    for st_id in payload.student_ids:
        if not ObjectId.is_valid(st_id):
            raise BadRequestException(f"Invalid student ID: {st_id}")
        st = await db.students.find_one({"_id": ObjectId(st_id), "school_id": sid})
        if not st:
            raise BadRequestException(f"Student not found in this school: {st_id}")
        target_oids.append(ObjectId(st_id))

    current_oids = set(existing.get("linked_student_ids", []))
    if payload.mode == "replace":
        new_oids = set(target_oids)
    elif payload.mode == "add":
        new_oids = current_oids | set(target_oids)
    else:
        new_oids = current_oids - set(target_oids)

    removed = current_oids - new_oids
    added = new_oids - current_oids

    if removed:
        await db.students.update_many({"_id": {"$in": list(removed)}}, {"$pull": {"parent_ids": p_oid}})
    if added:
        await db.students.update_many({"_id": {"$in": list(added)}}, {"$addToSet": {"parent_ids": p_oid}})

    await db.parents.update_one(
        {"_id": p_oid},
        {"$set": {"linked_student_ids": list(new_oids), "updated_at": datetime.now(timezone.utc)}},
    )

    await record_audit_log(
        action="PARENT_STUDENTS_LINKED",
        entity_type="parent",
        entity_id=parent_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"mode": payload.mode, "linked_count": len(new_oids)},
    )
    updated = await db.parents.find_one({"_id": p_oid})
    return await _hydrate_parent(db, updated)


async def reset_parent_password(school_id: str, parent_id: str, new_password: str, actor: UserMeOut) -> None:
    if not ObjectId.is_valid(parent_id):
        raise BadRequestException("Invalid parent ID")
    db = get_database()
    existing = await db.parents.find_one({"_id": ObjectId(parent_id), "school_id": ObjectId(school_id)})
    if not existing:
        raise NotFoundException("Parent not found")

    await db.users.update_one(
        {"_id": existing["user_id"]},
        {
            "$set": {
                "password_hash": hash_password(new_password),
                "must_change_password": True,
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    await db.refresh_tokens.update_many({"user_id": existing["user_id"]}, {"$set": {"revoked": True}})
    await record_audit_log(
        action="PARENT_PASSWORD_RESET",
        entity_type="parent",
        entity_id=parent_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
    )


async def create_parent_invitation(
    db,
    school_oid: ObjectId,
    parent_oid: ObjectId,
    user_oid: ObjectId,
    actor: UserMeOut,
    ttl_hours: int = 72,
) -> Tuple[str, str, datetime]:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=ttl_hours)
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    # Invalidate any prior unused tokens for this parent
    await db.parent_invitations.update_many(
        {"parent_id": parent_oid, "used_at": None},
        {"$set": {"used_at": now}},
    )
    await db.parent_invitations.insert_one(
        {
            "school_id": school_oid,
            "parent_id": parent_oid,
            "user_id": user_oid,
            "token_hash": token_hash,
            "created_by_user_id": ObjectId(actor.id),
            "created_at": now,
            "expires_at": expires_at,
            "used_at": None,
        }
    )
    settings = get_settings()
    base_url = settings.FRONTEND_URL.split(",")[0].strip().rstrip("/")
    activation_url = f"{base_url}/activate-account?token={raw_token}"
    return raw_token, activation_url, expires_at


async def issue_parent_invitation(school_id: str, parent_id: str, actor: UserMeOut) -> ParentInviteOut:
    if not ObjectId.is_valid(parent_id):
        raise BadRequestException("Invalid parent ID")
    db = get_database()
    sid = ObjectId(school_id)
    p_oid = ObjectId(parent_id)
    parent = await db.parents.find_one({"_id": p_oid, "school_id": sid})
    if not parent:
        raise NotFoundException("Parent not found")

    raw_token, activation_url, expires_at = await create_parent_invitation(
        db, sid, p_oid, parent["user_id"], actor
    )
    await record_audit_log(
        action="PARENT_INVITATION_ISSUED",
        entity_type="parent",
        entity_id=parent_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
    )
    return ParentInviteOut(
        parent_id=parent_id,
        activation_token=raw_token,
        activation_url=activation_url,
        expires_at=expires_at,
        invitation_status="PENDING",
    )


async def deactivate_parent(school_id: str, parent_id: str, actor: UserMeOut) -> None:
    if not ObjectId.is_valid(parent_id):
        raise BadRequestException("Invalid parent ID")
    db = get_database()
    sid = ObjectId(school_id)
    p_oid = ObjectId(parent_id)
    existing = await db.parents.find_one({"_id": p_oid, "school_id": sid})
    if not existing:
        raise NotFoundException("Parent not found")

    now = datetime.now(timezone.utc)
    await db.parents.update_one(
        {"_id": p_oid},
        {"$set": {"account_status": AccountStatus.INACTIVE.value, "updated_at": now}},
    )
    await db.users.update_one(
        {"_id": existing["user_id"]},
        {"$set": {"account_status": AccountStatus.INACTIVE.value, "updated_at": now}},
    )
    await db.refresh_tokens.update_many({"user_id": existing["user_id"]}, {"$set": {"revoked": True}})
    await record_audit_log(
        action="PARENT_DEACTIVATED",
        entity_type="parent",
        entity_id=parent_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
    )
