from fastapi import APIRouter, Cookie, Depends, Query, Request, Response
from app.core.config import get_settings
from app.dependencies.auth import get_current_user
from app.schemas.auth import (
    ActivateParentRequest,
    ActivationStatusOut,
    AuthResponse,
    ChangePasswordRequest,
    LoginRequest,
    UserMeOut,
)
from app.schemas.common import MessageResponse
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])
REFRESH_COOKIE_NAME = "schoolride_refresh_token"


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="lax",
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/api/v1/auth",
    )


@router.post("/login", response_model=AuthResponse)
async def login(payload: LoginRequest, request: Request, response: Response):
    client_ip = request.client.host if request.client else "unknown"
    auth_resp, refresh_token = await auth_service.login_user(payload, client_ip)
    _set_refresh_cookie(response, refresh_token)
    return auth_resp


@router.post("/refresh", response_model=AuthResponse)
async def refresh(
    response: Response,
    schoolride_refresh_token: str | None = Cookie(default=None),
):
    auth_resp, new_refresh = await auth_service.refresh_access_token(schoolride_refresh_token)
    _set_refresh_cookie(response, new_refresh)
    return auth_resp


@router.post("/logout", response_model=MessageResponse)
async def logout(
    response: Response,
    schoolride_refresh_token: str | None = Cookie(default=None),
    current_user: UserMeOut = Depends(get_current_user),
):
    await auth_service.logout_user(schoolride_refresh_token, current_user)
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/v1/auth")
    return MessageResponse(message="Logged out successfully")


@router.get("/me", response_model=UserMeOut)
async def get_me(current_user: UserMeOut = Depends(get_current_user)):
    return current_user


@router.post("/change-password", response_model=MessageResponse)
async def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    current_user: UserMeOut = Depends(get_current_user),
):
    await auth_service.change_password(current_user.id, payload)
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/v1/auth")
    return MessageResponse(message="Password updated successfully. Please sign in again.")


@router.get("/activation-status", response_model=ActivationStatusOut)
async def activation_status(token: str = Query(..., min_length=16, max_length=256)):
    return await auth_service.get_activation_status(token)


@router.post("/activate-parent", response_model=MessageResponse)
async def activate_parent(payload: ActivateParentRequest):
    await auth_service.activate_parent_account(payload.token, payload.new_password)
    return MessageResponse(message="Parent account activated successfully. You may now sign in.")
