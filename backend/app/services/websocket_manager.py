from typing import Dict, Optional, Set
from fastapi import WebSocket
from app.core.logging import logger
from app.models.enums import UserRole


class TrackingConnectionManager:
    """Role-aware, school-scoped WebSocket connection manager."""

    def __init__(self) -> None:
        # school_id -> set of (websocket, role, user_id, frozenset(allowed_vehicle_ids))
        self.school_connections: Dict[str, Set[tuple[WebSocket, str, str, frozenset[str]]]] = {}

    async def connect(
        self,
        websocket: WebSocket,
        school_id: str,
        role: str,
        user_id: str,
        allowed_vehicle_ids: Optional[Set[str]] = None,
        already_accepted: bool = False,
    ) -> None:
        if not already_accepted:
            await websocket.accept()
        allowed = frozenset(allowed_vehicle_ids or set())
        self.school_connections.setdefault(school_id, set()).add((websocket, role, user_id, allowed))
        logger.debug("WS connected: school=%s role=%s user=%s vehicles=%s", school_id, role, user_id, len(allowed))

    def disconnect(self, websocket: WebSocket, school_id: str) -> None:
        conns = self.school_connections.get(school_id)
        if not conns:
            return
        self.school_connections[school_id] = {c for c in conns if c[0] is not websocket}
        if not self.school_connections[school_id]:
            self.school_connections.pop(school_id, None)

    async def broadcast_vehicle_update(self, school_id: str, vehicle_id: str, payload: dict) -> None:
        conns = list(self.school_connections.get(school_id, set()))
        dead: list[WebSocket] = []
        for ws, role, _uid, allowed_vehicles in conns:
            if role == UserRole.SCHOOL_ADMIN.value:
                allowed = True
            elif role in (UserRole.DRIVER.value, UserRole.PARENT.value):
                allowed = vehicle_id in allowed_vehicles
            else:
                allowed = False

            if not allowed:
                continue

            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)

        for ws in dead:
            self.disconnect(ws, school_id)

    async def broadcast_to_user(self, school_id: str, user_id: str, payload: dict) -> None:
        conns = list(self.school_connections.get(school_id, set()))
        dead: list[WebSocket] = []
        for ws, _role, uid, _vehicles in conns:
            if uid != user_id:
                continue
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws, school_id)

    async def broadcast_to_admins(self, school_id: str, payload: dict) -> None:
        conns = list(self.school_connections.get(school_id, set()))
        dead: list[WebSocket] = []
        for ws, role, _uid, _vehicles in conns:
            if role != UserRole.SCHOOL_ADMIN.value:
                continue
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws, school_id)


ws_manager = TrackingConnectionManager()
