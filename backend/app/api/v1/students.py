from typing import Optional
from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from app.dependencies.auth import require_school_admin
from app.schemas.auth import UserMeOut
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.student import (
    BulkImportConfirmRequest,
    BulkImportConfirmResponse,
    BulkImportPreviewResponse,
    StudentCreate,
    StudentOut,
    StudentUpdate,
    UnifiedStudentRegistrationRequest,
    UnifiedStudentRegistrationResponse,
)
from app.services import student_service

router = APIRouter(prefix="/students", tags=["Students"])


@router.get("", response_model=PaginatedResponse[StudentOut])
async def list_students(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = None,
    class_name: Optional[str] = None,
    division: Optional[str] = None,
    vehicle_id: Optional[str] = None,
    allocation_status: Optional[str] = None,
    account_status: Optional[str] = None,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await student_service.list_students(
        school_id=current_user.school_id,
        page=page,
        page_size=page_size,
        search=search,
        class_name=class_name,
        division=division,
        vehicle_id=vehicle_id,
        allocation_status=allocation_status,
        account_status=account_status,
    )


@router.post("", response_model=StudentOut, status_code=201)
async def create_student(payload: StudentCreate, current_user: UserMeOut = Depends(require_school_admin)):
    return await student_service.create_student(current_user.school_id, payload, current_user)


@router.post("/unified", response_model=UnifiedStudentRegistrationResponse, status_code=201)
async def register_student_unified(
    payload: UnifiedStudentRegistrationRequest,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await student_service.register_student_unified(current_user.school_id, payload, current_user)


@router.get("/parent-lookup")
async def lookup_parent(
    mobile: str = Query(..., min_length=7, max_length=25),
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await student_service.lookup_parent_by_mobile(current_user.school_id, mobile)


@router.get("/bulk-import/template")
async def download_bulk_template(current_user: UserMeOut = Depends(require_school_admin)):
    csv_data = student_service.get_bulk_import_template_csv()
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="schoolride_student_import_template.csv"'},
    )


@router.post("/bulk-import/preview", response_model=BulkImportPreviewResponse)
async def preview_bulk_import(
    file: UploadFile = File(...),
    current_user: UserMeOut = Depends(require_school_admin),
):
    content = (await file.read()).decode("utf-8-sig", errors="replace")
    return await student_service.preview_bulk_student_import(current_user.school_id, content)


@router.post("/bulk-import/confirm", response_model=BulkImportConfirmResponse)
async def confirm_bulk_import(
    payload: BulkImportConfirmRequest,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await student_service.confirm_bulk_student_import(current_user.school_id, payload.rows, current_user)


@router.get("/{student_id}", response_model=StudentOut)
async def get_student(student_id: str, current_user: UserMeOut = Depends(require_school_admin)):
    return await student_service.get_student(current_user.school_id, student_id)


@router.put("/{student_id}", response_model=StudentOut)
async def update_student(
    student_id: str,
    payload: StudentUpdate,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await student_service.update_student(current_user.school_id, student_id, payload, current_user)


@router.delete("/{student_id}", response_model=MessageResponse)
async def deactivate_student(student_id: str, current_user: UserMeOut = Depends(require_school_admin)):
    await student_service.deactivate_student(current_user.school_id, student_id, current_user)
    return MessageResponse(message="Student deactivated successfully")
