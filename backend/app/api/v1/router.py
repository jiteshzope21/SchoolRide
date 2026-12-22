from fastapi import APIRouter
from app.api.v1 import (
    admin,
    allocations,
    announcements,
    attendance,
    auth,
    dispatch,
    drivers,
    driver_portal,
    emergencies,
    geofences,
    gps,
    gps_health,
    monitoring,
    notifications,
    parents,
    parent_portal,
    reports,
    route_optimization,
    routes,
    safety_events,
    students,
    trips,
    vehicles,
    ws,
)

api_v1_router = APIRouter(prefix="/api/v1")

api_v1_router.include_router(auth.router)
api_v1_router.include_router(admin.router)
api_v1_router.include_router(students.router)
api_v1_router.include_router(parents.router)
api_v1_router.include_router(drivers.router)
api_v1_router.include_router(vehicles.router)
api_v1_router.include_router(routes.router)
api_v1_router.include_router(route_optimization.router)
api_v1_router.include_router(allocations.router)
api_v1_router.include_router(dispatch.router)
api_v1_router.include_router(driver_portal.router)
api_v1_router.include_router(parent_portal.router)
api_v1_router.include_router(trips.router)
api_v1_router.include_router(attendance.router)
api_v1_router.include_router(gps.router)
api_v1_router.include_router(gps_health.router)
api_v1_router.include_router(geofences.router)
api_v1_router.include_router(monitoring.router)
api_v1_router.include_router(safety_events.router)
api_v1_router.include_router(notifications.router)
api_v1_router.include_router(announcements.router)
api_v1_router.include_router(emergencies.router)
api_v1_router.include_router(reports.router)
api_v1_router.include_router(ws.router)
