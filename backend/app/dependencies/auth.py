from typing import Callable, Iterable
import jwt
from bson import ObjectId
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.core.exceptions import ForbiddenException, UnauthorizedException
from app.core.security import decode_token
from app.database.mongodb import get_database
from app.models.enums import AccountStatus, UserRole
from app.schemas.auth import UserMeOut

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
) -> UserMeOut:
    if not credentials or not credentials.credentials:
        raise UnauthorizedException("Authentication credentials were not provided")

    try:
        payload = decode_token(credentials.credentials)
    except jwt.ExpiredSignatureError:
        raise UnauthorizedException("Access token has expired")
    except jwt.PyJWTError:
        raise UnauthorizedException("Invalid access token")

    if payload.get("type") != "access":
        raise UnauthorizedException("Invalid token type")

    user_id = payload.get("sub")
    if not user_id or not ObjectId.is_valid(user_id):
        raise UnauthorizedException("Invalid token subject")

    db = get_database()
    user = await db.users.find_one({"_id": ObjectId(user_id)})
    if not user:
        raise UnauthorizedException("User account no longer exists")

    if user.get("account_status") != AccountStatus.ACTIVE.value:
        raise ForbiddenException("Account is inactive or suspended")

    school_name = None
    if user.get("school_id"):
        school = await db.schools.find_one({"_id": user["school_id"]}, {"name": 1})
        if school:
            school_name = school.get("name")

    return UserMeOut(
        id=str(user["_id"]),
        school_id=str(user["school_id"]),
        school_name=school_name,
        role=UserRole(user["role"]),
        full_name=user.get("full_name", ""),
        email=user.get("email"),
        mobile_number=user.get("mobile_number"),
        account_status=AccountStatus(user["account_status"]),
        must_change_password=bool(user.get("must_change_password", False)),
    )


def require_roles(*allowed_roles: UserRole) -> Callable:
    role_values = {r.value for r in allowed_roles}

    async def role_dependency(current_user: UserMeOut = Depends(get_current_user)) -> UserMeOut:
        if current_user.role.value not in role_values:
            raise ForbiddenException("Insufficient role permissions")
        if current_user.must_change_password:
            raise ForbiddenException("Password change required before accessing this resource")
        return current_user

    return role_dependency


require_school_admin = require_roles(UserRole.SCHOOL_ADMIN)
require_driver = require_roles(UserRole.DRIVER)
require_parent = require_roles(UserRole.PARENT)
require_any_authenticated = get_current_user
