import math
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from bson import ObjectId
from app.core.exceptions import BadRequestException, NotFoundException
from app.database.mongodb import get_database
from app.integrations.maps.routing import get_routing_provider
from app.models.enums import OperationalStatus, RouteType, StopType
from app.schemas.auth import UserMeOut
from app.schemas.common import LatLng, PaginatedResponse
from app.schemas.route import (
    ReorderStopsRequest,
    RouteCreate,
    RouteOut,
    RouteStopCreate,
    RouteStopOut,
    RouteStopUpdate,
    RouteUpdate,
)
from app.services.audit_service import record_audit_log


def _to_stop_out(doc: dict) -> RouteStopOut:
    coords = doc["location"]["coordinates"]
    return RouteStopOut(
        id=str(doc["_id"]),
        school_id=str(doc["school_id"]),
        route_id=str(doc["route_id"]),
        stop_name=doc["stop_name"],
        address=doc["address"],
        location=LatLng(lat=coords[1], lng=coords[0]),
        sequence_number=doc["sequence_number"],
        geofence_radius_meters=doc.get("geofence_radius_meters", 150),
        stop_type=StopType(doc.get("stop_type", "BOTH")),
    )


async def _recalculate_route_geometry(db, route_doc: dict) -> dict:
    school = await db.schools.find_one({"_id": route_doc["school_id"]}, {"location": 1})
    school_coords = school.get("location", {}).get("coordinates", [77.2090, 28.6139]) if school else [77.2090, 28.6139]
    school_latlng = (school_coords[1], school_coords[0])

    start_coords = route_doc["starting_location"]["coordinates"]
    start_latlng = (start_coords[1], start_coords[0])

    stops = await db.route_stops.find(
        {"route_id": route_doc["_id"], "school_id": route_doc["school_id"]}
    ).sort("sequence_number", 1).to_list(length=500)

    stop_latlngs: List[Tuple[float, float]] = [
        (s["location"]["coordinates"][1], s["location"]["coordinates"][0]) for s in stops
    ]

    if route_doc.get("route_type") == RouteType.AFTERNOON_DROP.value:
        waypoints = [school_latlng] + stop_latlngs
    else:
        waypoints = [start_latlng] + stop_latlngs + [school_latlng]

    provider = get_routing_provider()
    result = await provider.calculate_route(waypoints)

    await db.routes.update_one(
        {"_id": route_doc["_id"]},
        {
            "$set": {
                "estimated_distance_meters": result.distance_meters,
                "estimated_duration_seconds": result.duration_seconds,
                "polyline_coordinates": result.coordinates,
                "routing_provider": result.provider,
                "is_approximate_route": result.is_approximate,
                "ordered_stop_ids": [s["_id"] for s in stops],
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    return await db.routes.find_one({"_id": route_doc["_id"]})


async def _hydrate_route(db, doc: dict) -> RouteOut:
    stops = await db.route_stops.find(
        {"route_id": doc["_id"], "school_id": doc["school_id"]}
    ).sort("sequence_number", 1).to_list(length=500)

    veh_summary = None
    if doc.get("assigned_vehicle_id"):
        v = await db.vehicles.find_one({"_id": doc["assigned_vehicle_id"]}, {"registration_number": 1, "capacity": 1})
        if v:
            veh_summary = {"id": str(v["_id"]), "registration_number": v["registration_number"], "capacity": v["capacity"]}

    drv_summary = None
    if doc.get("assigned_driver_id"):
        d = await db.drivers.find_one({"_id": doc["assigned_driver_id"]}, {"full_name": 1, "mobile_number": 1})
        if d:
            drv_summary = {"id": str(d["_id"]), "full_name": d["full_name"], "mobile_number": d["mobile_number"]}

    school = await db.schools.find_one({"_id": doc["school_id"]}, {"location": 1})
    school_coords = school.get("location", {}).get("coordinates", [77.2090, 28.6139]) if school else [77.2090, 28.6139]

    start_coords = doc["starting_location"]["coordinates"]

    return RouteOut(
        id=str(doc["_id"]),
        school_id=str(doc["school_id"]),
        route_name=doc["route_name"],
        route_type=RouteType(doc["route_type"]),
        starting_location_name=doc["starting_location_name"],
        starting_location=LatLng(lat=start_coords[1], lng=start_coords[0]),
        school_destination=LatLng(lat=school_coords[1], lng=school_coords[0]),
        ordered_stop_ids=[str(sid) for sid in doc.get("ordered_stop_ids", [])],
        stops=[_to_stop_out(s) for s in stops],
        assigned_vehicle_id=str(doc["assigned_vehicle_id"]) if doc.get("assigned_vehicle_id") else None,
        assigned_vehicle_summary=veh_summary,
        assigned_driver_id=str(doc["assigned_driver_id"]) if doc.get("assigned_driver_id") else None,
        assigned_driver_summary=drv_summary,
        estimated_distance_meters=float(doc.get("estimated_distance_meters", 0.0)),
        estimated_duration_seconds=float(doc.get("estimated_duration_seconds", 0.0)),
        polyline_coordinates=[tuple(p) for p in doc.get("polyline_coordinates", [])],
        routing_provider=doc.get("routing_provider"),
        is_approximate_route=bool(doc.get("is_approximate_route", True)),
        status=OperationalStatus(doc.get("status", "ACTIVE")),
        created_at=doc.get("created_at"),
    )


async def list_routes(
    school_id: str,
    page: int = 1,
    page_size: int = 20,
    route_type: Optional[str] = None,
    status: Optional[str] = None,
) -> PaginatedResponse[RouteOut]:
    db = get_database()
    query: dict = {"school_id": ObjectId(school_id)}
    if route_type:
        query["route_type"] = route_type
    if status:
        query["status"] = status

    total = await db.routes.count_documents(query)
    skip = (page - 1) * page_size
    cursor = db.routes.find(query).sort("created_at", -1).skip(skip).limit(page_size)
    items = [await _hydrate_route(db, doc) async for doc in cursor]
    return PaginatedResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=max(1, math.ceil(total / page_size)),
    )


async def get_route(school_id: str, route_id: str) -> RouteOut:
    if not ObjectId.is_valid(route_id):
        raise BadRequestException("Invalid route ID")
    db = get_database()
    doc = await db.routes.find_one({"_id": ObjectId(route_id), "school_id": ObjectId(school_id)})
    if not doc:
        raise NotFoundException("Route not found")
    return await _hydrate_route(db, doc)


async def create_route(school_id: str, payload: RouteCreate, actor: UserMeOut) -> RouteOut:
    db = get_database()
    sid = ObjectId(school_id)
    now = datetime.now(timezone.utc)

    v_oid = None
    if payload.assigned_vehicle_id:
        if not ObjectId.is_valid(payload.assigned_vehicle_id):
            raise BadRequestException("Invalid vehicle ID")
        v = await db.vehicles.find_one({"_id": ObjectId(payload.assigned_vehicle_id), "school_id": sid})
        if not v:
            raise NotFoundException("Assigned vehicle not found in this school")
        if v.get("operational_status") != OperationalStatus.ACTIVE.value:
            raise BadRequestException("Cannot assign an inactive or maintenance vehicle to a route")
        v_oid = v["_id"]

    d_oid = None
    if payload.assigned_driver_id:
        if not ObjectId.is_valid(payload.assigned_driver_id):
            raise BadRequestException("Invalid driver ID")
        d = await db.drivers.find_one({"_id": ObjectId(payload.assigned_driver_id), "school_id": sid})
        if not d:
            raise NotFoundException("Assigned driver not found in this school")
        if d.get("account_status") != "ACTIVE":
            raise BadRequestException("Cannot assign an inactive driver to a route")
        d_oid = d["_id"]

    doc = {
        "school_id": sid,
        "route_name": payload.route_name.strip(),
        "route_type": payload.route_type.value,
        "starting_location_name": payload.starting_location_name.strip(),
        "starting_location": {
            "type": "Point",
            "coordinates": [payload.starting_location.lng, payload.starting_location.lat],
        },
        "ordered_stop_ids": [],
        "assigned_vehicle_id": v_oid,
        "assigned_driver_id": d_oid,
        "estimated_distance_meters": 0.0,
        "estimated_duration_seconds": 0.0,
        "polyline_coordinates": [],
        "status": payload.status.value,
        "created_at": now,
        "updated_at": now,
    }
    res = await db.routes.insert_one(doc)
    created = await db.routes.find_one({"_id": res.inserted_id})
    created = await _recalculate_route_geometry(db, created)

    await record_audit_log(
        action="ROUTE_CREATED",
        entity_type="route",
        entity_id=str(res.inserted_id),
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"route_name": doc["route_name"], "route_type": doc["route_type"]},
    )
    return await _hydrate_route(db, created)


async def update_route(school_id: str, route_id: str, payload: RouteUpdate, actor: UserMeOut) -> RouteOut:
    if not ObjectId.is_valid(route_id):
        raise BadRequestException("Invalid route ID")
    db = get_database()
    sid = ObjectId(school_id)
    r_oid = ObjectId(route_id)
    existing = await db.routes.find_one({"_id": r_oid, "school_id": sid})
    if not existing:
        raise NotFoundException("Route not found")

    updates: dict = {"updated_at": datetime.now(timezone.utc)}
    if payload.route_name is not None:
        updates["route_name"] = payload.route_name.strip()
    if payload.route_type is not None:
        updates["route_type"] = payload.route_type.value
    if payload.starting_location_name is not None:
        updates["starting_location_name"] = payload.starting_location_name.strip()
    if payload.starting_location is not None:
        updates["starting_location"] = {
            "type": "Point",
            "coordinates": [payload.starting_location.lng, payload.starting_location.lat],
        }
    if payload.assigned_vehicle_id is not None:
        if payload.assigned_vehicle_id == "":
            updates["assigned_vehicle_id"] = None
        else:
            if not ObjectId.is_valid(payload.assigned_vehicle_id):
                raise BadRequestException("Invalid vehicle ID")
            v = await db.vehicles.find_one({"_id": ObjectId(payload.assigned_vehicle_id), "school_id": sid})
            if not v:
                raise NotFoundException("Vehicle not found")
            updates["assigned_vehicle_id"] = v["_id"]
    if payload.assigned_driver_id is not None:
        if payload.assigned_driver_id == "":
            updates["assigned_driver_id"] = None
        else:
            if not ObjectId.is_valid(payload.assigned_driver_id):
                raise BadRequestException("Invalid driver ID")
            d = await db.drivers.find_one({"_id": ObjectId(payload.assigned_driver_id), "school_id": sid})
            if not d:
                raise NotFoundException("Driver not found")
            updates["assigned_driver_id"] = d["_id"]
    if payload.status is not None:
        updates["status"] = payload.status.value

    await db.routes.update_one({"_id": r_oid}, {"$set": updates})
    updated = await db.routes.find_one({"_id": r_oid})
    updated = await _recalculate_route_geometry(db, updated)

    await record_audit_log(
        action="ROUTE_UPDATED",
        entity_type="route",
        entity_id=route_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"updated_fields": list(updates.keys())},
    )
    return await _hydrate_route(db, updated)


async def add_stop_to_route(school_id: str, route_id: str, payload: RouteStopCreate, actor: UserMeOut) -> RouteOut:
    if not ObjectId.is_valid(route_id):
        raise BadRequestException("Invalid route ID")
    db = get_database()
    sid = ObjectId(school_id)
    r_oid = ObjectId(route_id)
    route = await db.routes.find_one({"_id": r_oid, "school_id": sid})
    if not route:
        raise NotFoundException("Route not found")

    current_count = await db.route_stops.count_documents({"route_id": r_oid, "school_id": sid})
    now = datetime.now(timezone.utc)
    stop_doc = {
        "school_id": sid,
        "route_id": r_oid,
        "stop_name": payload.stop_name.strip(),
        "address": payload.address.strip(),
        "location": {"type": "Point", "coordinates": [payload.location.lng, payload.location.lat]},
        "sequence_number": current_count + 1,
        "geofence_radius_meters": payload.geofence_radius_meters,
        "stop_type": payload.stop_type.value,
        "created_at": now,
        "updated_at": now,
    }
    await db.route_stops.insert_one(stop_doc)
    updated = await _recalculate_route_geometry(db, route)

    await record_audit_log(
        action="ROUTE_STOP_ADDED",
        entity_type="route",
        entity_id=route_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"stop_name": stop_doc["stop_name"]},
    )
    return await _hydrate_route(db, updated)


async def remove_stop_from_route(school_id: str, route_id: str, stop_id: str, actor: UserMeOut) -> RouteOut:
    if not ObjectId.is_valid(route_id) or not ObjectId.is_valid(stop_id):
        raise BadRequestException("Invalid route or stop ID")
    db = get_database()
    sid = ObjectId(school_id)
    r_oid = ObjectId(route_id)
    s_oid = ObjectId(stop_id)

    route = await db.routes.find_one({"_id": r_oid, "school_id": sid})
    if not route:
        raise NotFoundException("Route not found")

    res = await db.route_stops.delete_one({"_id": s_oid, "route_id": r_oid, "school_id": sid})
    if res.deleted_count == 0:
        raise NotFoundException("Stop not found on this route")

    # Resequence remaining stops
    remaining = await db.route_stops.find({"route_id": r_oid, "school_id": sid}).sort("sequence_number", 1).to_list(500)
    for idx, st in enumerate(remaining, start=1):
        await db.route_stops.update_one({"_id": st["_id"]}, {"$set": {"sequence_number": idx}})

    updated = await _recalculate_route_geometry(db, route)
    await record_audit_log(
        action="ROUTE_STOP_REMOVED",
        entity_type="route",
        entity_id=route_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
        metadata={"stop_id": stop_id},
    )
    return await _hydrate_route(db, updated)


async def reorder_route_stops(
    school_id: str, route_id: str, payload: ReorderStopsRequest, actor: UserMeOut
) -> RouteOut:
    if not ObjectId.is_valid(route_id):
        raise BadRequestException("Invalid route ID")
    db = get_database()
    sid = ObjectId(school_id)
    r_oid = ObjectId(route_id)
    route = await db.routes.find_one({"_id": r_oid, "school_id": sid})
    if not route:
        raise NotFoundException("Route not found")

    existing_stops = await db.route_stops.find({"route_id": r_oid, "school_id": sid}).to_list(500)
    existing_ids = {str(s["_id"]) for s in existing_stops}
    if set(payload.ordered_stop_ids) != existing_ids or len(payload.ordered_stop_ids) != len(existing_ids):
        raise BadRequestException("ordered_stop_ids must contain exactly all stops belonging to this route")

    for idx, sid_str in enumerate(payload.ordered_stop_ids, start=1):
        await db.route_stops.update_one(
            {"_id": ObjectId(sid_str), "route_id": r_oid},
            {"$set": {"sequence_number": idx}},
        )

    updated = await _recalculate_route_geometry(db, route)
    await record_audit_log(
        action="ROUTE_STOPS_REORDERED",
        entity_type="route",
        entity_id=route_id,
        actor_id=actor.id,
        actor_role=actor.role.value,
        school_id=school_id,
    )
    return await _hydrate_route(db, updated)
