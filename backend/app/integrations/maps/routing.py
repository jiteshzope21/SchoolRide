import hashlib
import math
from abc import ABC, abstractmethod
from typing import List, Tuple
import httpx
from pydantic import BaseModel
from app.core.config import get_settings
from app.core.logging import logger
from app.integrations.cache.redis_client import cache_service


class RouteGeometryResult(BaseModel):
    distance_meters: float
    duration_seconds: float
    coordinates: List[Tuple[float, float]]  # [lat, lng] pairs for Leaflet
    provider: str
    is_approximate: bool = False


class DistanceMatrixResult(BaseModel):
    durations_seconds: List[List[float]]
    distances_meters: List[List[float]]
    provider: str
    is_approximate: bool = False


def _haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _decode_polyline6(encoded: str) -> List[Tuple[float, float]]:
    coords: List[Tuple[float, float]] = []
    index, lat, lng = 0, 0, 0
    length = len(encoded)
    while index < length:
        for is_lng in (False, True):
            shift, result = 0, 0
            while index < length:
                b = ord(encoded[index]) - 63
                index += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lng:
                lng += delta
            else:
                lat += delta
        coords.append((lat / 1e6, lng / 1e6))
    return coords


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


def compute_haversine_matrix(waypoints: List[Tuple[float, float]]) -> DistanceMatrixResult:
    n = len(waypoints)
    dists = [[0.0] * n for _ in range(n)]
    durs = [[0.0] * n for _ in range(n)]
    speed_mps = 25.0 * 1000.0 / 3600.0
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            d = _haversine_meters(waypoints[i][0], waypoints[i][1], waypoints[j][0], waypoints[j][1])
            dists[i][j] = round(d, 1)
            durs[i][j] = round(d / speed_mps, 1)
    return DistanceMatrixResult(
        durations_seconds=durs,
        distances_meters=dists,
        provider="haversine_fallback",
        is_approximate=True,
    )


def _waypoint_cache_key(prefix: str, waypoints: List[Tuple[float, float]]) -> str:
    raw = "|".join(f"{round(lat, 5)},{round(lng, 5)}" for lat, lng in waypoints)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"routing:{prefix}:{digest}"


class RoutingProvider(ABC):
    @abstractmethod
    async def calculate_route(self, waypoints: List[Tuple[float, float]]) -> RouteGeometryResult:
        """waypoints are [(lat, lng), ...]"""
        pass

    async def calculate_matrix(self, waypoints: List[Tuple[float, float]]) -> DistanceMatrixResult:
        return compute_haversine_matrix(waypoints)


class OSRMRoutingProvider(RoutingProvider):
    async def calculate_route(self, waypoints: List[Tuple[float, float]]) -> RouteGeometryResult:
        if len(waypoints) < 2:
            return compute_straight_line_fallback(waypoints)
        settings = get_settings()
        cache_key = _waypoint_cache_key("osrm_route", waypoints)
        cached = await cache_service.get_json(cache_key)
        if cached:
            try:
                return RouteGeometryResult(**cached)
            except Exception:
                pass

        coord_str = ";".join(f"{lng},{lat}" for lat, lng in waypoints)
        url = f"{settings.OSRM_BASE_URL.rstrip('/')}/route/v1/driving/{coord_str}"
        params = {"overview": "full", "geometries": "geojson"}
        try:
            async with httpx.AsyncClient(timeout=settings.ROUTING_TIMEOUT_SECONDS) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                data = resp.json()
                routes = data.get("routes") or []
                if not routes:
                    return compute_straight_line_fallback(waypoints)
                route = routes[0]
                geojson_coords = route["geometry"]["coordinates"]  # [lng, lat]
                leaflet_coords = [(float(c[1]), float(c[0])) for c in geojson_coords]
                result = RouteGeometryResult(
                    distance_meters=float(route["distance"]),
                    duration_seconds=float(route["duration"]),
                    coordinates=leaflet_coords,
                    provider="osrm",
                    is_approximate=False,
                )
                await cache_service.set_json(
                    cache_key, result.model_dump(), ttl_seconds=settings.ROUTING_CACHE_TTL_SECONDS
                )
                return result
        except Exception as exc:
            logger.warning("OSRM routing failed, using straight-line fallback: %s", exc)
            return compute_straight_line_fallback(waypoints)

    async def calculate_matrix(self, waypoints: List[Tuple[float, float]]) -> DistanceMatrixResult:
        if len(waypoints) < 2:
            return compute_haversine_matrix(waypoints)
        settings = get_settings()
        cache_key = _waypoint_cache_key("osrm_matrix", waypoints)
        cached = await cache_service.get_json(cache_key)
        if cached:
            try:
                return DistanceMatrixResult(**cached)
            except Exception:
                pass

        coord_str = ";".join(f"{lng},{lat}" for lat, lng in waypoints)
        url = f"{settings.OSRM_BASE_URL.rstrip('/')}/table/v1/driving/{coord_str}"
        params = {"annotations": "duration,distance"}
        try:
            async with httpx.AsyncClient(timeout=settings.ROUTING_TIMEOUT_SECONDS) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                data = resp.json()
                durs = data.get("durations")
                dists = data.get("distances")
                if not durs or not dists:
                    return compute_haversine_matrix(waypoints)
                n = len(waypoints)
                clean_durs = [[float(durs[i][j] or 0.0) for j in range(n)] for i in range(n)]
                clean_dists = [[float(dists[i][j] or 0.0) for j in range(n)] for i in range(n)]
                res = DistanceMatrixResult(
                    durations_seconds=clean_durs,
                    distances_meters=clean_dists,
                    provider="osrm",
                    is_approximate=False,
                )
                await cache_service.set_json(
                    cache_key, res.model_dump(), ttl_seconds=settings.ROUTING_CACHE_TTL_SECONDS
                )
                return res
        except Exception as exc:
            logger.warning("OSRM matrix failed, using haversine fallback: %s", exc)
            return compute_haversine_matrix(waypoints)


class ValhallaRoutingProvider(RoutingProvider):
    async def calculate_route(self, waypoints: List[Tuple[float, float]]) -> RouteGeometryResult:
        if len(waypoints) < 2:
            return compute_straight_line_fallback(waypoints)
        settings = get_settings()
        cache_key = _waypoint_cache_key("valhalla_route", waypoints)
        cached = await cache_service.get_json(cache_key)
        if cached:
            try:
                return RouteGeometryResult(**cached)
            except Exception:
                pass

        url = f"{settings.VALHALLA_BASE_URL.rstrip('/')}/route"
        body = {
            "locations": [{"lat": lat, "lon": lng} for lat, lng in waypoints],
            "costing": "auto",
            "directions_options": {"units": "kilometers"},
        }
        try:
            async with httpx.AsyncClient(timeout=settings.ROUTING_TIMEOUT_SECONDS) as client:
                resp = await client.post(url, json=body)
                resp.raise_for_status()
                data = resp.json()
                trip = data.get("trip") or {}
                legs = trip.get("legs") or []
                summary = trip.get("summary") or {}
                if not legs:
                    return compute_straight_line_fallback(waypoints)
                coords: List[Tuple[float, float]] = []
                for leg in legs:
                    shape = leg.get("shape")
                    if shape:
                        coords.extend(_decode_polyline6(shape))
                if not coords:
                    coords = waypoints
                result = RouteGeometryResult(
                    distance_meters=round(float(summary.get("length", 0.0)) * 1000.0, 1),
                    duration_seconds=round(float(summary.get("time", 0.0)), 1),
                    coordinates=coords,
                    provider="valhalla",
                    is_approximate=False,
                )
                await cache_service.set_json(
                    cache_key, result.model_dump(), ttl_seconds=settings.ROUTING_CACHE_TTL_SECONDS
                )
                return result
        except Exception as exc:
            logger.warning("Valhalla routing failed, using straight-line fallback: %s", exc)
            return compute_straight_line_fallback(waypoints)


def get_routing_provider() -> RoutingProvider:
    settings = get_settings()
    if settings.ROUTING_PROVIDER.lower() == "valhalla":
        return ValhallaRoutingProvider()
    return OSRMRoutingProvider()
