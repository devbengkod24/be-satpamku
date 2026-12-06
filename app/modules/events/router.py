import uuid

import jwt
from fastapi import (
    APIRouter,
    Depends,
    Query,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.core.security import decode_token
from app.infra.minio_client import MinioStorageClient
from app.modules.audit.repository import AuditLogRepository
from app.modules.audit.service import AuditLogService
from app.modules.events.repository import EventRepository
from app.modules.events.schemas import (
    AnnotatorVerifyRequest,
    BulkVerifyRequest,
    EventRead,
    UserFeedbackRequest,
)
from app.modules.events.service import EventService
from app.modules.events.ws_manager import alarm_ws_manager
from app.modules.users.models import User, UserRole
from app.modules.users.repository import UserRepository

router = APIRouter(tags=["events"])


def _get_service(db: AsyncSession = Depends(get_db)) -> EventService:
    return EventService(
        EventRepository(db),
        AuditLogService(AuditLogRepository(db)),
        MinioStorageClient(),
    )


@router.get("/events", response_model=list[EventRead])
async def list_my_events(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    service: EventService = Depends(_get_service),
) -> list[EventRead]:
    return await service.list_user_events(current_user, limit=limit, offset=offset)


@router.get("/events/{event_id}", response_model=EventRead)
async def get_my_event(
    event_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    service: EventService = Depends(_get_service),
) -> EventRead:
    return await service.get_user_event(event_id, current_user)


@router.patch("/events/{event_id}/feedback", response_model=EventRead)
async def submit_user_feedback(
    event_id: uuid.UUID,
    payload: UserFeedbackRequest,
    current_user: User = Depends(get_current_user),
    service: EventService = Depends(_get_service),
) -> EventRead:
    return await service.submit_user_feedback(event_id, payload.feedback, current_user)


@router.get("/admin/events", response_model=list[EventRead])
async def list_events_admin(
    unverified_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(
        require_roles(UserRole.ANNOTATOR, UserRole.ADMIN_OPS, UserRole.SUPER_ADMIN)
    ),
    service: EventService = Depends(_get_service),
) -> list[EventRead]:
    return await service.list_admin_events(
        unverified_only=unverified_only, limit=limit, offset=offset
    )


@router.patch("/admin/events/{event_id}/verify", response_model=EventRead)
async def verify_event_admin(
    event_id: uuid.UUID,
    payload: AnnotatorVerifyRequest,
    actor: User = Depends(
        require_roles(UserRole.ANNOTATOR, UserRole.ADMIN_OPS, UserRole.SUPER_ADMIN)
    ),
    service: EventService = Depends(_get_service),
) -> EventRead:
    return await service.verify_event(event_id, payload, actor)


@router.post("/admin/events/bulk-verify", response_model=list[EventRead])
async def bulk_verify_events(
    payload: BulkVerifyRequest,
    actor: User = Depends(
        require_roles(UserRole.ANNOTATOR, UserRole.ADMIN_OPS, UserRole.SUPER_ADMIN)
    ),
    service: EventService = Depends(_get_service),
) -> list[EventRead]:
    return await service.bulk_verify(payload, actor)


@router.get("/admin/events/export-csv", response_class=PlainTextResponse)
async def export_events_csv(
    _: User = Depends(
        require_roles(UserRole.ANNOTATOR, UserRole.ADMIN_OPS, UserRole.SUPER_ADMIN)
    ),
    service: EventService = Depends(_get_service),
) -> PlainTextResponse:
    csv_text = await service.export_labels_csv()
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="labels.csv"'},
    )


@router.websocket("/ws/alarms")
async def websocket_alarms(
    websocket: WebSocket,
    token: str = Query(...),
    db: AsyncSession = Depends(get_db),
) -> None:
    try:
        payload = decode_token(token)
        if payload.get("type") != "access" or not payload.get("sub"):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    user = await UserRepository(db).get_by_id(user_id)
    if user is None or not user.is_active:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await alarm_ws_manager.connect(websocket, user.id, user.role)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        alarm_ws_manager.disconnect(websocket)
