from fastapi import APIRouter, Depends
from app.dependencies.auth import require_driver
from app.schemas.auth import UserMeOut
from app.services import portal_service

router = APIRouter(prefix="/driver", tags=["Driver Portal"])


@router.get("/dashboard")
async def driver_dashboard(current_user: UserMeOut = Depends(require_driver)):
    return await portal_service.get_driver_dashboard_data(current_user)


@router.get("/my-vehicle")
async def driver_vehicle(current_user: UserMeOut = Depends(require_driver)):
    data = await portal_service.get_driver_dashboard_data(current_user)
    return {"assigned_vehicle": data["assigned_vehicle"], "assigned_student_count": data["assigned_student_count"]}


@router.get("/my-students")
async def driver_students(current_user: UserMeOut = Depends(require_driver)):
    return {"items": await portal_service.get_driver_students(current_user)}


@router.get("/my-routes")
async def driver_routes(current_user: UserMeOut = Depends(require_driver)):
    data = await portal_service.get_driver_dashboard_data(current_user)
    return {"items": data["assigned_routes"]}
