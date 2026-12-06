import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import require_roles
from app.modules.admin_stats.repository import AdminStatsRepository
from app.modules.admin_stats.schemas import AdminStatsResponse
from app.modules.audit.repository import AuditLogRepository
from app.modules.audit.service import AuditLogService
from app.modules.users.models import User, UserRole
from app.modules.users.repository import UserRepository
from app.modules.users.schemas import UserRead

router = APIRouter(prefix="/admin", tags=["admin-stats"])


class CustomerActivePatch(BaseModel):
    is_active: bool
    reason: str | None = None


@router.get("/stats", response_model=AdminStatsResponse)
async def get_admin_stats(
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    db: AsyncSession = Depends(get_db),
) -> AdminStatsResponse:
    data = await AdminStatsRepository(db).fetch_stats()
    return AdminStatsResponse(**data)


@router.patch("/customers/{user_id}/active", response_model=UserRead)
async def set_customer_active_status(
    user_id: uuid.UUID,
    payload: CustomerActivePatch,
    actor: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    db: AsyncSession = Depends(get_db),
) -> User:
    repo = UserRepository(db)
    target = await repo.get_by_id(user_id)
    if target is None or target.role != UserRole.USER:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pelanggan tidak ditemukan.",
        )

    old_val = target.is_active
    target.is_active = payload.is_active
    await AuditLogService(AuditLogRepository(db)).record(
        actor=actor,
        action="customer.active_update",
        target_type="user",
        target_id=target.id,
        reason=payload.reason,
        diff={"is_active": {"old": old_val, "new": payload.is_active}},
    )
    await db.commit()
    await db.refresh(target)
    return target
