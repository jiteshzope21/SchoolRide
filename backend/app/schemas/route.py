from datetime import datetime
from typing import List, Optional, Tuple
from pydantic import BaseModel, Field
from app.models.enums import OperationalStatus, RouteType, StopType
from app.schemas.common import LatLng


class RouteStopCreate(BaseModel):
    stop_name: str = Field(..., min_length=2, max_length=150)
    address: str = Field(..., min_length=2, max_length=350)
    location: LatLng
    geofence_radius_meters: int = Field(default=150, ge=30, le=1000)
    stop_type: StopType = StopType.BOTH


class RouteStopUpdate(BaseModel):
    stop_name: Optional[str] = Field(None, min_length=2, max_length=150)
    address: Optional[str] = Field(None, min_length=2, max_length=350)
    location: Optional[LatLng] = None
    geofence_radius_meters: Optional[int] = Field(None, ge=30, le=1000)
    stop_type: Optional[StopType] = None


class RouteStopOut(BaseModel):
    id: str
    school_id: str
    route_id: str
    stop_name: str
    address: str
    location: LatLng
    sequence_number: int
    geofence_radius_meters: int
    stop_type: StopType


class ReorderStopsRequest(BaseModel):
    ordered_stop_ids: List[str] = Field(..., min_length=1)


class RouteCreate(BaseModel):
    route_name: str = Field(..., min_length=2, max_length=150)
    route_type: RouteType = RouteType.MORNING_PICKUP
    starting_location_name: str = Field(..., min_length=2, max_length=200)
    starting_location: LatLng
    assigned_vehicle_id: Optional[str] = None
    assigned_driver_id: Optional[str] = None
    status: OperationalStatus = OperationalStatus.ACTIVE


class RouteUpdate(BaseModel):
    route_name: Optional[str] = Field(None, min_length=2, max_length=150)
    route_type: Optional[RouteType] = None
    starting_location_name: Optional[str] = Field(None, min_length=2, max_length=200)
    starting_location: Optional[LatLng] = None
    assigned_vehicle_id: Optional[str] = None
    assigned_driver_id: Optional[str] = None
    status: Optional[OperationalStatus] = None


class RouteOut(BaseModel):
    id: str
    school_id: str
    route_name: str
    route_type: RouteType
    starting_location_name: str
    starting_location: LatLng
    school_destination: Optional[LatLng] = None
    ordered_stop_ids: List[str] = Field(default_factory=list)
    stops: List[RouteStopOut] = Field(default_factory=list)
    assigned_vehicle_id: Optional[str] = None
    assigned_vehicle_summary: Optional[dict] = None
    assigned_driver_id: Optional[str] = None
    assigned_driver_summary: Optional[dict] = None
    estimated_distance_meters: float = 0.0
    estimated_duration_seconds: float = 0.0
    polyline_coordinates: List[Tuple[float, float]] = Field(default_factory=list)
    routing_provider: Optional[str] = None
    is_approximate_route: bool = True
    status: OperationalStatus
    created_at: Optional[datetime] = None
