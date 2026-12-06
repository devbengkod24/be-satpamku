import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import require_roles
from app.infra.redis_client import get_redis
from app.modules.audit.repository import AuditLogRepository
from app.modules.audit.service import AuditLogService
from app.modules.users.models import User, UserRole
from app.modules.workers.models import CameraAssignment
from app.modules.workers.repository import WorkerRepository
from app.modules.workers.schemas import (
    CameraAssignmentRead,
    WorkerRead,
    WorkerRegisterRequest,
    WorkerUpdateRequest,
)
from app.modules.workers.service import WorkerService

router = APIRouter(prefix="/admin", tags=["workers"])


def _get_service(db: AsyncSession = Depends(get_db)) -> WorkerService:
    return WorkerService(
        WorkerRepository(db),
        AuditLogService(AuditLogRepository(db)),
        redis=get_redis(),
    )


@router.get("/workers", response_model=list[WorkerRead])
async def list_workers(
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: WorkerService = Depends(_get_service),
) -> list[WorkerRead]:
    return await service.list_workers()


@router.post("/workers", response_model=WorkerRead, status_code=status.HTTP_201_CREATED)
async def register_worker(
    payload: WorkerRegisterRequest,
    actor: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: WorkerService = Depends(_get_service),
) -> WorkerRead:
    return await service.register_worker(payload, actor)


@router.patch("/workers/{worker_id}", response_model=WorkerRead)
async def update_worker(
    worker_id: uuid.UUID,
    payload: WorkerUpdateRequest,
    actor: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: WorkerService = Depends(_get_service),
) -> WorkerRead:
    return await service.update_worker(worker_id, payload, actor)


@router.get("/assignments", response_model=list[CameraAssignmentRead])
async def list_assignments(
    active_only: bool = Query(default=False),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: WorkerService = Depends(_get_service),
) -> list[CameraAssignment]:
    return await service.list_assignments(active_only=active_only)
