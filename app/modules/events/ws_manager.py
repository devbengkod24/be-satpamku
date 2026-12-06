import uuid
from dataclasses import dataclass

from fastapi import WebSocket

from app.modules.users.models import UserRole


@dataclass
class _ClientConn:
    websocket: WebSocket
    user_id: uuid.UUID
    role: UserRole


class AlarmConnectionManager:
    def __init__(self) -> None:
        self._connections: list[_ClientConn] = []

    async def connect(
        self, websocket: WebSocket, user_id: uuid.UUID, role: UserRole
    ) -> None:
        await websocket.accept()
        self._connections.append(
            _ClientConn(websocket=websocket, user_id=user_id, role=role)
        )

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections = [
            c for c in self._connections if c.websocket is not websocket
        ]

    async def broadcast_alarm(
        self, owner_user_id: uuid.UUID, payload: dict
    ) -> None:
        admin_roles = {UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS, UserRole.ANNOTATOR}
        stale: list[WebSocket] = []

        for conn in list(self._connections):
            if conn.user_id != owner_user_id and conn.role not in admin_roles:
                continue
            try:
                await conn.websocket.send_json(payload)
            except Exception:
                stale.append(conn.websocket)

        for ws in stale:
            self.disconnect(ws)


alarm_ws_manager = AlarmConnectionManager()
