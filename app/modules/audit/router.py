from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import require_roles
from app.modules.audit.models import AuditLog
from app.modules.audit.repository import AuditLogRepository
from app.modules.audit.schemas import AuditLogRead
from app.modules.audit.service import AuditLogService
from app.modules.users.models import User, UserRole

router = APIRouter(prefix="/admin/audit-logs", tags=["audit"])


def _get_audit_service(db: AsyncSession = Depends(get_db)) -> AuditLogService:
    return AuditLogService(AuditLogRepository(db))


@router.get("", response_model=list[AuditLogRead])
async def list_audit_logs(
    action: str | None = Query(default=None),
    target_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: AuditLogService = Depends(_get_audit_service),
) -> list[AuditLog]:
    return await service.list_logs(
        action=action,
        target_type=target_type,
        limit=limit,
        offset=offset,
    )
