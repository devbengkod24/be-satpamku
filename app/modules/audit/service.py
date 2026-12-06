import uuid

from app.modules.audit.models import AuditLog
from app.modules.audit.repository import AuditLogRepository
from app.modules.users.models import User


class AuditLogService:

    def __init__(self, repo: AuditLogRepository) -> None:
        self.repo = repo

    async def record(
        self,
        *,
        actor: User,
        action: str,
        target_type: str,
        target_id: uuid.UUID | None = None,
        reason: str | None = None,
        diff: dict | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            actor_id=actor.id,
            actor_role=actor.role.value,
            action=action,
            target_type=target_type,
            target_id=target_id,
            reason=reason,
            diff=diff or {},
        )
        return await self.repo.create(entry)

    async def list_logs(
        self,
        *,
        action: str | None = None,
        target_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AuditLog]:
        return await self.repo.list_logs(
            action=action,
            target_type=target_type,
            limit=limit,
            offset=offset,
        )
