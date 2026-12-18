import math
from abc import ABC, abstractmethod
from typing import List, Tuple
import httpx
from pydantic import BaseModel
from app.core.config import get_settings
from app.core.logging import logger


class RouteGeometryResult(BaseModel):
    distance_meters: float
    duration_seconds: float
    coordinates: List[Tuple[float, float]]  # [lat, lng] pairs for Leaflet
    provider: str
    is_approximate: bool = False


def _haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def compute_straight_line_fallback(waypoints: List[Tuple[float, float]]) -> RouteGeometryResult:
    if len(waypoints) < 2:
        return RouteGeometryResult(
            distance_meters=0.0,
            duration_seconds=0.0,
            coordinates=waypoints,
            provider="straight_line_fallback",
            is_approximate=True,
        )
    total_dist = 0.0
    for i in range(len(waypoints) - 1):
        total_dist += _haversine_meters(
            waypoints[i][0], waypoints[i][1], waypoints[i + 1][0], waypoints[i + 1][1]
        )
    # Conservative 25 km/h urban school bus estimate for fallback visualization
    est_seconds = (total_dist / 1000.0) / 25.0 * 3600.0
    return RouteGeometryResult(
        distance_meters=round(total_dist, 1),
        duration_seconds=round(est_seconds, 1),
        coordinates=waypoints,
        provider="straight_line_fallback",
        is_approximate=True,
    )


class RoutingProvider(ABC):
    @abstractmethod
    async def calculate_route(self, waypoints: List[Tuple[float, float]]) -> RouteGeometryResult:
        """waypoints are [(lat, lng), ...]"""
        pass


class OSRMRoutingProvider(RoutingProvider):
    async def calculate_route(self, waypoints: List[Tuple[float, float]]) -> RouteGeometryResult:
        if len(waypoints) < 2:
            return compute_straight_line_fallback(waypoints)
        settings = get_settings()
        coord_str = ";".join(f"{lng},{lat}" for lat, lng in waypoints)
        url = f"{settings.OSRM_BASE_URL.rstrip('/')}/route/v1/driving/{coord_str}"
        params = {"overview": "full", "geometries": "geojson"}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                data = resp.json()
                routes = data.get("routes") or []
                if not routes:
                    return compute_straight_line_fallback(waypoints)
                route = routes[0]
                geojson_coords = route["geometry"]["coordinates"]  # [lng, lat]
                leaflet_coords = [(float(c[1]), float(c[0])) for c in geojson_coords]
                return RouteGeometryResult(
                    distance_meters=float(route["distance"]),
                    duration_seconds=float(route["duration"]),
                    coordinates=leaflet_coords,
                    provider="osrm",
                    is_approximate=False,
                )
        except Exception as exc:
            logger.warning("OSRM routing failed, using straight-line fallback: %s", exc)
            return compute_straight_line_fallback(waypoints)


def get_routing_provider() -> RoutingProvider:
    settings = get_settings()
    if settings.ROUTING_PROVIDER.lower() == "osrm":
        return OSRMRoutingProvider()
    return OSRMRoutingProvider()
