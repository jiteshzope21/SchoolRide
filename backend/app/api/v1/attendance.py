from fastapi import APIRouter, Depends
from app.dependencies.auth import require_roles, require_school_admin
from app.models.enums import AttendanceStatus, UserRole
from app.schemas.attendance import AttendanceActionRequest, AttendanceCorrectionRequest, TripAttendanceOut
from app.schemas.auth import UserMeOut
from app.services import attendance_service

router = APIRouter(prefix="/attendance", tags=["Trip Attendance"])


@router.get("/trips/{trip_id}", response_model=list[TripAttendanceOut])
async def get_trip_attendance(
    trip_id: str,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await attendance_service.get_trip_attendance(trip_id, current_user)


@router.post("/board", response_model=TripAttendanceOut)
async def mark_boarded(
    payload: AttendanceActionRequest,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await attendance_service.mark_attendance_action(AttendanceStatus.BOARDED, payload, current_user)


@router.post("/drop-off", response_model=TripAttendanceOut)
async def mark_dropped_off(
    payload: AttendanceActionRequest,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await attendance_service.mark_attendance_action(AttendanceStatus.DROPPED_OFF, payload, current_user)


@router.post("/absent", response_model=TripAttendanceOut)
async def mark_absent(
    payload: AttendanceActionRequest,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await attendance_service.mark_attendance_action(AttendanceStatus.ABSENT, payload, current_user)


@router.post("/not-boarded", response_model=TripAttendanceOut)
async def mark_not_boarded(
    payload: AttendanceActionRequest,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await attendance_service.mark_attendance_action(AttendanceStatus.NOT_BOARDED, payload, current_user)


@router.post("/exception", response_model=TripAttendanceOut)
async def mark_exception(
    payload: AttendanceActionRequest,
    current_user: UserMeOut = Depends(require_roles(UserRole.SCHOOL_ADMIN, UserRole.DRIVER)),
):
    return await attendance_service.mark_attendance_action(AttendanceStatus.EXCEPTION, payload, current_user)


@router.put("/trips/{trip_id}/students/{student_id}/correct", response_model=TripAttendanceOut)
async def correct_attendance(
    trip_id: str,
    student_id: str,
    payload: AttendanceCorrectionRequest,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await attendance_service.correct_attendance(trip_id, student_id, payload, current_user)
