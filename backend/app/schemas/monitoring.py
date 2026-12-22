from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field
from app.models.enums import ETAConfidence, ETAMode, GeofenceEventType, RouteDeviationStatus, TripStatus


class StopETAOut(BaseModel):
    stop_id: str
    stop_name: str
    sequence_number: int
    distance_meters: Optional[float] = None
    eta_seconds: Optional[float] = None
    estimated_arrival_at: Optional[datetime] = None
    status: str  # COMPLETED | ARRIVED | UPCOMING


class TripETAOut(BaseModel):
    trip_id: str
    vehicle_id: str
    eta_mode: ETAMode
    confidence: ETAConfidence = ETAConfidence.APPROXIMATE_ONLY
    historical_sample_count: int = 0
    historical_avg_duration_seconds: Optional[float] = None
    next_stop_id: Optional[str] = None
    next_stop_name: Optional[str] = None
    next_stop_eta_seconds: Optional[float] = None
    remaining_trip_seconds: Optional[float] = None
    stops: List[StopETAOut] = Field(default_factory=list)
    calculated_at: datetime
    note: Optional[str] = None


class GeofenceEventOut(BaseModel):
    id: str
    school_id: str
    trip_id: str
    vehicle_id: str
    stop_id: str
    stop_name: str
    event_type: GeofenceEventType
    latitude: float
    longitude: float
    distance_meters: float
    timestamp: datetime


class LiveFleetVehicleOut(BaseModel):
    vehicle_id: str
    registration_number: str
    vehicle_type: str
    capacity: int
    operational_status: str
    assigned_driver: Optional[dict] = None
    active_trip: Optional[dict] = None
    live_location: Optional[dict] = None
    gps_connection_status: str  # LIVE | STALE | UNAVAILABLE
    marker_state: str  # MOVING | STATIONARY | GPS_UNAVAILABLE | ROUTE_DEVIATION | TRIP_COMPLETED
    deviation_status: RouteDeviationStatus = RouteDeviationStatus.NORMAL
    next_stop: Optional[dict] = None
    eta: Optional[TripETAOut] = None
    route_polyline: List[List[float]] = Field(default_factory=list)
    is_approximate_route: bool = True
