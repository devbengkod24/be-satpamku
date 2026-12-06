import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.modules.audit.repository import AuditLogRepository
from app.modules.audit.service import AuditLogService
from app.modules.detection_models.models import DetectionModel
from app.modules.detection_models.repository import DetectionModelRepository
from app.modules.detection_models.schemas import (
    DetectionModelCreate,
    DetectionModelRead,
    DetectionModelUpdate,
    ThresholdsUpdate,
)
from app.modules.detection_models.service import DetectionModelService
from app.modules.users.models import User, UserRole

router = APIRouter(tags=["detection-models"])


def _get_service(db: AsyncSession = Depends(get_db)) -> DetectionModelService:
    return DetectionModelService(
        DetectionModelRepository(db),
        AuditLogService(AuditLogRepository(db)),
    )


@router.get("/models", response_model=list[DetectionModelRead])
async def list_active_models(
    _: User = Depends(get_current_user),
    service: DetectionModelService = Depends(_get_service),
) -> list[DetectionModel]:
    return await service.list_models(active_only=True)


@router.get("/admin/models", response_model=list[DetectionModelRead])
async def list_all_models_admin(
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: DetectionModelService = Depends(_get_service),
) -> list[DetectionModel]:
    return await service.list_models(active_only=False)


@router.post("/admin/models", response_model=DetectionModelRead, status_code=status.HTTP_201_CREATED)
async def create_model(
    payload: DetectionModelCreate,
    actor: User = Depends(require_roles(UserRole.SUPER_ADMIN)),
    service: DetectionModelService = Depends(_get_service),
) -> DetectionModel:
    return await service.create_model(payload, actor)


@router.patch("/admin/models/{model_id}", response_model=DetectionModelRead)
async def update_model(
    model_id: uuid.UUID,
    payload: DetectionModelUpdate,
    actor: User = Depends(require_roles(UserRole.SUPER_ADMIN)),
    service: DetectionModelService = Depends(_get_service),
) -> DetectionModel:
    return await service.update_model(model_id, payload, actor)


@router.patch("/admin/models/{model_id}/thresholds", response_model=DetectionModelRead)
async def update_model_thresholds(
    model_id: uuid.UUID,
    payload: ThresholdsUpdate,
    actor: User = Depends(require_roles(UserRole.SUPER_ADMIN)),
    service: DetectionModelService = Depends(_get_service),
) -> DetectionModel:
    return await service.update_thresholds(model_id, payload, actor)


@router.delete("/admin/models/{model_id}", response_model=DetectionModelRead)
async def deactivate_model(
    model_id: uuid.UUID,
    actor: User = Depends(require_roles(UserRole.SUPER_ADMIN)),
    service: DetectionModelService = Depends(_get_service),
) -> DetectionModel:
    return await service.deactivate_model(model_id, actor)
