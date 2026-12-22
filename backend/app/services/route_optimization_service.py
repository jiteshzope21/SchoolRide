from datetime import datetime, timezone
from typing import List, Optional, Tuple
from bson import ObjectId
from pydantic import BaseModel
from app.core.exceptions import BadRequestException, NotFoundException
from app.database.mongodb import get_database
from app.integrations.maps.routing import get_routing_provider
from app.models.enums import AllocationStatus, OptimizationStatus, RouteType
from app.schemas.auth import UserMeOut
from app.services.audit_service import record_audit_log


class OptimizeRouteRequest(BaseModel):
    route_id: str
    max_duration_minutes: Optional[int] = None


class ApplyOptimizationRequest(BaseModel):
    custom_stop_ids: Optional[List[str]] = None
    note: Optional[str] = None


def _sequence_cost(order: List[int], matrix: List[List[float]], anchor_idx: int, anchor_at_end: bool) -> float:
    if not order:
        return 0.0
    seq = order + [anchor_idx] if anchor_at_end else [anchor_idx] + order
    total = 0.0
    for i in range(len(seq) - 1):
        total += matrix[seq[i]][seq[i + 1]]
    return total


def _nearest_neighbour_2opt(
    stop_indices: List[int],
    dist_matrix: List[List[float]],
    anchor_idx: int,
    anchor_at_end: bool,
) -> List[int]:
    if len(stop_indices) <= 2:
        return list(stop_indices)

    remaining = set(stop_indices)
    if anchor_at_end:
        # Start from the stop furthest from school so the bus sweeps inward toward school
        start = max(remaining, key=lambda idx: dist_matrix[idx][anchor_idx])
    else:
        # Start from the stop closest to school
        start = min(remaining, key=lambda idx: dist_matrix[anchor_idx][idx])

    order = [start]
    remaining.remove(start)
    while remaining:
        last = order[-1]
        nxt = min(remaining, key=lambda idx: dist_matrix[last][idx])
        order.append(nxt)
        remaining.remove(nxt)

    # 2-opt local improvement
    best = list(order)
    best_cost = _sequence_cost(best, dist_matrix, anchor_idx, anchor_at_end)
    improved = True
    iterations = 0
    while improved and iterations < 100:
        improved = False
        iterations += 1
        for i in range(len(best) - 1):
            for j in range(i + 1, len(best)):
                if j - i == 1 and i == 0:
                    continue
                candidate = best[:i] + list(reversed(best[i : j + 1])) + best[j + 1 :]
                cand_cost = _sequence_cost(candidate, dist_matrix, anchor_idx, anchor_at_end)
                if cand_cost + 1.0 < best_cost:
                    best = candidate
                    best_cost = cand_cost
                    improved = True
    return best


def _serialize_opt(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "school_id": str(doc["school_id"]),
        "route_id": str(doc["route_id"]),
        "route_name": doc.get("route_name"),
        "route_type": doc.get("route_type"),
        "status": doc.get("status", OptimizationStatus.PROPOSED.value),
        "provider": doc.get("provider"),
        "is_road_network_verified": bool(doc.get("is_road_network_verified", False)),
        "verification_note": doc.get("verification_note"),
        "student_count": doc.get("student_count", 0),
        "vehicle_capacity": doc.get("vehicle_capacity", 0),
        "capacity_utilization_pct": doc.get("capacity_utilization_pct", 0.0),
        "existing_distance_meters": doc.get("existing_distance_meters", 0.0),
        "proposed_distance_meters": doc.get("proposed_distance_meters", 0.0),
        "distance_saved_meters": doc.get("distance_saved_meters", 0.0),
        "existing_duration_seconds": doc.get("existing_duration_seconds", 0.0),
        "proposed_duration_seconds": doc.get("proposed_duration_seconds", 0.0),
        "time_saved_seconds": doc.get("time_saved_seconds", 0.0),
        "exceeds_max_duration": bool(doc.get("exceeds_max_duration", False)),
        "existing_sequence": doc.get("existing_sequence", []),
        "proposed_sequence": doc.get("proposed_sequence", []),
        "existing_polyline": doc.get("existing_polyline", []),
        "proposed_polyline": doc.get("proposed_polyline", []),
        "created_at": doc["created_at"].isoformat() if hasattr(doc.get("created_at"), "isoformat") else doc.get("created_at"),
        "reviewed_at": doc["reviewed_at"].isoformat() if hasattr(doc.get("reviewed_at"), "isoformat") else doc.get("reviewed_at"),
    }


async def generate_route_optimization(
    school_id: str,
    payload: OptimizeRouteRequest,
    actor: UserMeOut,
) -> dict:
    if not ObjectId.is_valid(payload.route_id):
        raise BadRequestException("Invalid route_id")
    db = get_database()
    sid = ObjectId(school_id)
    r_oid = ObjectId(payload.route_id)

    route = await db.routes.find_one({"_id": r_oid, "school_id": sid})
    if not route:
        raise NotFoundException("Route not found")

    stops = await db.route_stops.find({"route_id": r_oid, "school_id": sid}).sort("sequence_number", 1).to_list(200)
    if len(stops) < 2:
        raise BadRequestException("At least 2 stops are required to generate route optimization")

    school = await db.schools.find_one({"_id": sid}, {"location": 1, "name": 1})
    s_coords = ((school or {}).get("location") or {}).get("coordinates") or [77.2090, 28.6139]
    school_latlng: Tuple[float, float] = (float(s_coords[1]), float(s_coords[0]))

    vehicle = None
    if route.get("assigned_vehicle_id"):
        vehicle = await db.vehicles.find_one({"_id": route["assigned_vehicle_id"], "school_id": sid})
    veh_cap = int((vehicle or {}).get("capacity", 0))

    student_count = await db.student_transport_allocations.count_documents({
        "school_id": sid,
        "allocation_status": AllocationStatus.ACTIVE.value,
        "$or": [{"morning_route_id": r_oid}, {"afternoon_route_id": r_oid}],
    })
    util_pct = round((student_count / veh_cap) * 100.0, 1) if veh_cap > 0 else 0.0

    # Waypoints: stops [0..N-1], school anchor at index N
    stop_waypoints: List[Tuple[float, float]] = []
    for s in stops:
        coords = (s.get("location") or {}).get("coordinates") or []
        if len(coords) != 2:
            raise BadRequestException(f"Stop '{s.get('stop_name')}' has missing coordinates")
        lng, lat = float(coords[0]), float(coords[1])
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0) or (lat == 0.0 and lng == 0.0):
            raise BadRequestException(f"Stop '{s.get('stop_name')}' has invalid coordinates ({lat}, {lng})")
        stop_waypoints.append((lat, lng))
    all_waypoints = stop_waypoints + [school_latlng]
    anchor_idx = len(stop_waypoints)
    anchor_at_end = route.get("route_type") != RouteType.AFTERNOON_DROP.value

    provider = get_routing_provider()
    matrix = await provider.calculate_matrix(all_waypoints)

    existing_indices = list(range(len(stops)))
    existing_dist = _sequence_cost(existing_indices, matrix.distances_meters, anchor_idx, anchor_at_end)
    existing_dur = _sequence_cost(existing_indices, matrix.durations_seconds, anchor_idx, anchor_at_end)

    proposed_indices = _nearest_neighbour_2opt(existing_indices, matrix.distances_meters, anchor_idx, anchor_at_end)
    proposed_dist = _sequence_cost(proposed_indices, matrix.distances_meters, anchor_idx, anchor_at_end)
    proposed_dur = _sequence_cost(proposed_indices, matrix.durations_seconds, anchor_idx, anchor_at_end)

    # Do not propose a worse order than existing
    if proposed_dist > existing_dist:
        proposed_indices = existing_indices
        proposed_dist = existing_dist
        proposed_dur = existing_dur

    ordered_waypoints = [stop_waypoints[i] for i in proposed_indices]
    full_proposed_wps = ordered_waypoints + [school_latlng] if anchor_at_end else [school_latlng] + ordered_waypoints
    route_geom = await provider.calculate_route(full_proposed_wps)

    is_verified = (not matrix.is_approximate) and (not route_geom.is_approximate)
    verification_note = (
        f"Road-network verified via {route_geom.provider.upper()}."
        if is_verified
        else "Approximate geographic calculation only (routing provider unavailable). Verify manually before applying."
    )

    def _seq_items(indices: List[int]) -> list[dict]:
        items = []
        for seq_num, idx in enumerate(indices, start=1):
            st = stops[idx]
            items.append({
                "stop_id": str(st["_id"]),
                "stop_name": st["stop_name"],
                "sequence_number": seq_num,
                "latitude": float(st["location"]["coordinates"][1]),
                "longitude": float(st["location"]["coordinates"][0]),
            })
        return items

    exceeds_max = bool(payload.max_duration_minutes and (proposed_dur / 60.0) > payload.max_duration_minutes)
    now = datetime.now(timezone.utc)

    rec_doc = {
        "school_id": sid,
        "route_id": r_oid,
        "route_name": route.get("route_name"),
        "route_type": route.get("route_type"),
        "status": OptimizationStatus.PROPOSED.value,
        "provider": route_geom.provider,
        "is_road_network_verified": is_verified,
        "verification_note": verification_note,
        "student_count": student_count,
        "vehicle_capacity": veh_cap,
        "capacity_utilization_pct": util_pct,
        "existing_distance_meters": round(existing_dist, 1),
        "proposed_distance_meters": round(proposed_dist, 1),
        "distance_saved_meters": round(max(0.0, existing_dist - proposed_dist), 1),
        "existing_duration_seconds": round(existing_dur, 1),
        "proposed_duration_seconds": round(proposed_dur, 1),
        "time_saved_seconds": round(max(0.0, existing_dur - proposed_dur), 1),
        "exceeds_max_duration": exceeds_max,
        "existing_sequence": _seq_items(existing_indices),
        "proposed_sequence": _seq_items(proposed_indices),
        "existing_polyline": route.get("polyline_coordinates") or stop_waypoints,
        "proposed_polyline": route_geom.coordinates,
        "created_by_user_id": ObjectId(actor.id),
        "created_at": now,
        "reviewed_at": None,
    }
    res = await db.route_optimization_recommendations.insert_one(rec_doc)
    rec_doc["_id"] = res.inserted_id

    await record_audit_log(
        action="ROUTE_OPTIMIZATION_GENERATED",
        entity_type="route",
        entity_id=payload.route_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={
            "recommendation_id": str(res.inserted_id),
            "distance_saved_meters": rec_doc["distance_saved_meters"],
            "is_road_network_verified": is_verified,
        },
    )
    return _serialize_opt(rec_doc)


async def list_route_optimizations(school_id: str, route_id: Optional[str] = None) -> list[dict]:
    db = get_database()
    q: dict = {"school_id": ObjectId(school_id)}
    if route_id and ObjectId.is_valid(route_id):
        q["route_id"] = ObjectId(route_id)
    docs = await db.route_optimization_recommendations.find(q).sort("created_at", -1).to_list(100)
    return [_serialize_opt(d) for d in docs]


async def apply_route_optimization(
    school_id: str,
    recommendation_id: str,
    payload: ApplyOptimizationRequest,
    actor: UserMeOut,
) -> dict:
    if not ObjectId.is_valid(recommendation_id):
        raise BadRequestException("Invalid recommendation_id")
    db = get_database()
    sid = ObjectId(school_id)
    rec_oid = ObjectId(recommendation_id)
    rec = await db.route_optimization_recommendations.find_one({"_id": rec_oid, "school_id": sid})
    if not rec:
        raise NotFoundException("Optimization recommendation not found")

    stops = await db.route_stops.find({"route_id": rec["route_id"], "school_id": sid}).to_list(200)
    stops_by_id = {str(s["_id"]): s for s in stops}

    if payload.custom_stop_ids:
        if set(payload.custom_stop_ids) != set(stops_by_id.keys()) or len(payload.custom_stop_ids) != len(stops):
            raise BadRequestException("custom_stop_ids must contain every stop of the route exactly once")
        ordered_ids = payload.custom_stop_ids
    else:
        ordered_ids = [item["stop_id"] for item in rec.get("proposed_sequence", []) if item["stop_id"] in stops_by_id]
        if len(ordered_ids) != len(stops):
            raise BadRequestException("Route stops have changed since this recommendation was generated")

    now = datetime.now(timezone.utc)
    waypoints: List[Tuple[float, float]] = []
    for idx, st_id in enumerate(ordered_ids, start=1):
        st = stops_by_id[st_id]
        await db.route_stops.update_one(
            {"_id": st["_id"], "school_id": sid},
            {"$set": {"sequence_number": idx, "updated_at": now}},
        )
        waypoints.append((float(st["location"]["coordinates"][1]), float(st["location"]["coordinates"][0])))

    provider = get_routing_provider()
    geom = await provider.calculate_route(waypoints)
    await db.routes.update_one(
        {"_id": rec["route_id"], "school_id": sid},
        {
            "$set": {
                "polyline_coordinates": geom.coordinates,
                "total_distance_meters": geom.distance_meters,
                "estimated_duration_seconds": geom.duration_seconds,
                "route_geometry_approximate": geom.is_approximate,
                "updated_at": now,
            }
        },
    )

    await db.route_optimization_recommendations.update_one(
        {"_id": rec_oid},
        {
            "$set": {
                "status": OptimizationStatus.ACCEPTED.value,
                "reviewed_by_user_id": ObjectId(actor.id),
                "reviewed_at": now,
                "review_note": payload.note,
            }
        },
    )
    await record_audit_log(
        action="ROUTE_OPTIMIZATION_ACCEPTED",
        entity_type="route",
        entity_id=str(rec["route_id"]),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"recommendation_id": recommendation_id, "custom_override": bool(payload.custom_stop_ids)},
    )
    updated = await db.route_optimization_recommendations.find_one({"_id": rec_oid})
    return _serialize_opt(updated)


async def reject_route_optimization(school_id: str, recommendation_id: str, actor: UserMeOut) -> dict:
    if not ObjectId.is_valid(recommendation_id):
        raise BadRequestException("Invalid recommendation_id")
    db = get_database()
    sid = ObjectId(school_id)
    rec_oid = ObjectId(recommendation_id)
    rec = await db.route_optimization_recommendations.find_one({"_id": rec_oid, "school_id": sid})
    if not rec:
        raise NotFoundException("Optimization recommendation not found")
    now = datetime.now(timezone.utc)
    await db.route_optimization_recommendations.update_one(
        {"_id": rec_oid},
        {"$set": {"status": OptimizationStatus.REJECTED.value, "reviewed_by_user_id": ObjectId(actor.id), "reviewed_at": now}},
    )
    await record_audit_log(
        action="ROUTE_OPTIMIZATION_REJECTED",
        entity_type="route",
        entity_id=str(rec["route_id"]),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"recommendation_id": recommendation_id},
    )
    updated = await db.route_optimization_recommendations.find_one({"_id": rec_oid})
    return _serialize_opt(updated)
