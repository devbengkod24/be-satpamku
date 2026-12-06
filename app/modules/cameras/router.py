import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.modules.audit.repository import AuditLogRepository
from app.modules.audit.service import AuditLogService
from app.modules.cameras.models import ApprovalStatus, CameraModel, DetectorProposal
from app.modules.cameras.repository import CameraRepository
from app.modules.cameras.schemas import (
    CameraApproveRequest,
    CameraCreate,
    CameraModelRead,
    CameraModelsPut,
    CameraRead,
    CameraRejectRequest,
    CameraToggleRequest,
    CameraUpdate,
    ProposalCreate,
    ProposalRead,
    ProposalRespond,
    RtspTestResult,
)
from app.modules.cameras.service import CameraService
from app.modules.detection_models.repository import DetectionModelRepository
from app.modules.users.models import User, UserRole

router = APIRouter(tags=["cameras"])


def _get_service(db: AsyncSession = Depends(get_db)) -> CameraService:
    return CameraService(
        CameraRepository(db),
        DetectionModelRepository(db),
        AuditLogService(AuditLogRepository(db)),
    )


@router.post("/cameras", response_model=CameraRead, status_code=status.HTTP_201_CREATED)
async def create_camera(
    payload: CameraCreate,
    current_user: User = Depends(get_current_user),
    service: CameraService = Depends(_get_service),
) -> CameraRead:
    return await service.create_camera(payload, current_user)


@router.get("/cameras", response_model=list[CameraRead])
async def list_my_cameras(
    current_user: User = Depends(get_current_user),
    service: CameraService = Depends(_get_service),
) -> list[CameraRead]:
    return await service.list_user_cameras(current_user)


@router.get("/cameras/{camera_id}", response_model=CameraRead)
async def get_my_camera(
    camera_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    service: CameraService = Depends(_get_service),
) -> CameraRead:
    return await service.get_user_camera(camera_id, current_user)


@router.patch("/cameras/{camera_id}", response_model=CameraRead)
async def update_my_camera(
    camera_id: uuid.UUID,
    payload: CameraUpdate,
    current_user: User = Depends(get_current_user),
    service: CameraService = Depends(_get_service),
) -> CameraRead:
    return await service.update_camera(camera_id, payload, current_user)


@router.delete("/cameras/{camera_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_my_camera(
    camera_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    service: CameraService = Depends(_get_service),
) -> None:
    await service.delete_camera(camera_id, current_user)


@router.put("/cameras/{camera_id}/models", response_model=list[CameraModelRead])
async def set_camera_models(
    camera_id: uuid.UUID,
    payload: CameraModelsPut,
    current_user: User = Depends(get_current_user),
    service: CameraService = Depends(_get_service),
) -> list[CameraModel]:
    return await service.set_camera_models(
        camera_id, payload.model_ids, payload.configs, current_user
    )


@router.post("/cameras/{camera_id}/toggle", response_model=CameraRead)
async def toggle_camera(
    camera_id: uuid.UUID,
    payload: CameraToggleRequest,
    current_user: User = Depends(get_current_user),
    service: CameraService = Depends(_get_service),
) -> CameraRead:
    return await service.toggle_camera(camera_id, payload.desired_on, current_user)


@router.get("/cameras/{camera_id}/live-url")
async def get_camera_live_url(
    camera_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    service: CameraService = Depends(_get_service),
) -> dict:
    return await service.get_live_url(camera_id, current_user)


@router.get("/cameras/{camera_id}/proposals", response_model=list[ProposalRead])
async def list_camera_proposals(
    camera_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    service: CameraService = Depends(_get_service),
) -> list[DetectorProposal]:
    return await service.list_proposals(camera_id, current_user)


@router.post(
    "/cameras/{camera_id}/proposals/{proposal_id}/respond",
    response_model=ProposalRead,
)
async def respond_camera_proposal(
    camera_id: uuid.UUID,
    proposal_id: uuid.UUID,
    payload: ProposalRespond,
    current_user: User = Depends(get_current_user),
    service: CameraService = Depends(_get_service),
) -> DetectorProposal:
    return await service.respond_proposal(
        camera_id, proposal_id, payload.decision, current_user
    )


@router.get("/admin/cameras", response_model=list[CameraRead])
async def list_cameras_admin(
    status_filter: ApprovalStatus | None = Query(default=None, alias="status"),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: CameraService = Depends(_get_service),
) -> list[CameraRead]:
    return await service.list_for_admin(status_filter)


@router.post("/admin/cameras/{camera_id}/test", response_model=RtspTestResult)
async def test_camera_connection(
    camera_id: uuid.UUID,
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: CameraService = Depends(_get_service),
) -> RtspTestResult:
    return await service.test_connection(camera_id)


@router.post("/admin/cameras/{camera_id}/approve", response_model=CameraRead)
async def approve_camera(
    camera_id: uuid.UUID,
    payload: CameraApproveRequest,
    actor: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: CameraService = Depends(_get_service),
) -> CameraRead:
    return await service.approve_camera(camera_id, payload.review_note, actor)


@router.post("/admin/cameras/{camera_id}/reject", response_model=CameraRead)
async def reject_camera(
    camera_id: uuid.UUID,
    payload: CameraRejectRequest,
    actor: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: CameraService = Depends(_get_service),
) -> CameraRead:
    return await service.reject_camera(camera_id, payload.review_note, actor)


@router.post(
    "/admin/cameras/{camera_id}/proposals",
    response_model=ProposalRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_detector_proposal(
    camera_id: uuid.UUID,
    payload: ProposalCreate,
    actor: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: CameraService = Depends(_get_service),
) -> DetectorProposal:
    return await service.create_proposal(camera_id, payload, actor)
