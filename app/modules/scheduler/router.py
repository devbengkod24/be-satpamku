from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import require_roles
from app.infra.redis_client import get_redis
from app.modules.scheduler.repository import SchedulerRepository
from app.modules.scheduler.runner import _shared_idle_tracker, _shared_provisioner
from app.modules.scheduler.schemas import ReconcileSummary, WaitingCameraRead
from app.modules.scheduler.service import SchedulerService
from app.modules.users.models import User, UserRole

router = APIRouter(prefix="/admin/scheduler", tags=["scheduler"])


def _get_service(db: AsyncSession = Depends(get_db)) -> SchedulerService:
    return SchedulerService(
        SchedulerRepository(db),
        redis=get_redis(),
        provisioner=_shared_provisioner,
        idle_tracker=_shared_idle_tracker,
    )


@router.post("/reconcile", response_model=ReconcileSummary)
async def trigger_reconcile(
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: SchedulerService = Depends(_get_service),
) -> ReconcileSummary:
    return await service.reconcile_once()


@router.get("/waiting", response_model=list[WaitingCameraRead])
async def list_waiting_cameras(
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: SchedulerService = Depends(_get_service),
) -> list[WaitingCameraRead]:
    return await service.list_waiting_cameras()
