from datetime import datetime, timezone
import asyncio
import json
from typing import Optional, Set
import jwt
from bson import ObjectId
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from app.core.security import decode_token
from app.database.mongodb import get_database
from app.models.enums import AccountStatus, AllocationStatus, UserRole
from app.services.websocket_manager import ws_manager

router = APIRouter(prefix="/ws", tags=["WebSocket"])


@router.websocket("/tracking")
async def tracking_websocket(websocket: WebSocket, token: Optional[str] = Query(default=None)):
    auth_token = token
    accepted_early = False

    if not auth_token:
        await websocket.accept()
        accepted_early = True
        try:
            raw = await asyncio.wait_for(websocket.receive_text(), timeout=5.0)
            msg = json.loads(raw)
            if msg.get("type") != "auth" or not msg.get("token"):
                await websocket.close(code=4001)
                return
            auth_token = msg["token"]
        except Exception:
            await websocket.close(code=4001)
            return

    try:
        payload = decode_token(auth_token)
        if payload.get("type") != "access":
            await websocket.close(code=4001)
            return
        user_id = payload.get("sub")
        if not user_id or not ObjectId.is_valid(user_id):
            await websocket.close(code=4001)
            return
    except jwt.PyJWTError:
        await websocket.close(code=4001)
        return

    db = get_database()
    user = await db.users.find_one({"_id": ObjectId(user_id)})
    if not user or user.get("account_status") != AccountStatus.ACTIVE.value or user.get("must_change_password"):
        await websocket.close(code=4003)
        return

    role = user["role"]
    school_id = str(user["school_id"])
    allowed_vehicle_ids: Set[str] = set()

    if role == UserRole.DRIVER.value:
        drv = await db.drivers.find_one({"user_id": user["_id"], "school_id": user["school_id"]})
        if not drv or not drv.get("assigned_vehicle_id"):
            await websocket.close(code=4003)
            return
        allowed_vehicle_ids.add(str(drv["assigned_vehicle_id"]))
    elif role == UserRole.PARENT.value:
        parent = await db.parents.find_one({"user_id": user["_id"], "school_id": user["school_id"]})
        if not parent:
            await websocket.close(code=4003)
            return
        linked_students = parent.get("linked_student_ids", [])
        if linked_students:
            allocs = await db.student_transport_allocations.find(
                {
                    "school_id": user["school_id"],
                    "student_id": {"$in": linked_students},
                    "allocation_status": AllocationStatus.ACTIVE.value,
                },
                {"vehicle_id": 1, "afternoon_vehicle_id": 1},
            ).to_list(50)
            base_vids = set()
            for al in allocs:
                if al.get("vehicle_id"):
                    allowed_vehicle_ids.add(str(al["vehicle_id"]))
                    base_vids.add(al["vehicle_id"])
                if al.get("afternoon_vehicle_id"):
                    allowed_vehicle_ids.add(str(al["afternoon_vehicle_id"]))
                    base_vids.add(al["afternoon_vehicle_id"])
            if base_vids:
                today_str = datetime.now(timezone.utc).date().isoformat()
                subs = await db.vehicle_substitutions.find(
                    {
                        "school_id": user["school_id"],
                        "original_vehicle_id": {"$in": list(base_vids)},
                        "active": True,
                        "start_date": {"$lte": today_str},
                        "end_date": {"$gte": today_str},
                    },
                    {"substitute_vehicle_id": 1},
                ).to_list(50)
                for sub in subs:
                    if sub.get("substitute_vehicle_id"):
                        allowed_vehicle_ids.add(str(sub["substitute_vehicle_id"]))

    await ws_manager.connect(
        websocket=websocket,
        school_id=school_id,
        role=role,
        user_id=user_id,
        allowed_vehicle_ids=allowed_vehicle_ids,
        already_accepted=accepted_early,
    )
    if accepted_early:
        await websocket.send_json({"type": "auth_ok"})

    try:
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, school_id)
    except Exception:
        ws_manager.disconnect(websocket, school_id)
