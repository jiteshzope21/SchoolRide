from typing import Optional
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from app.dependencies.auth import require_school_admin
from app.schemas.auth import UserMeOut
from app.services import analytics_service

router = APIRouter(prefix="/reports", tags=["Analytics & Reports"])


@router.get("/overview")
async def reports_overview(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return await analytics_service.get_analytics_overview(current_user.school_id, start_date, end_date)


@router.get("/vehicles")
async def reports_vehicles(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return {"items": await analytics_service.get_vehicle_utilization_report(current_user.school_id, start_date, end_date)}


@router.get("/routes")
async def reports_routes(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: UserMeOut = Depends(require_school_admin),
):
    return {"items": await analytics_service.get_route_performance_report(current_user.school_id, start_date, end_date)}


@router.get("/export.csv")
async def export_csv(
    report_type: str = Query(default="trips", pattern="^(trips|vehicles|routes|incidents)$"),
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    current_user: UserMeOut = Depends(require_school_admin),
):
    csv_content = await analytics_service.export_report_csv(
        current_user.school_id, report_type=report_type, start_date=start_date, end_date=end_date
    )
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="schoolride_{report_type}_report.csv"'},
    )
