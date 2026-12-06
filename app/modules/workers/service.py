import uuid

from fastapi import HTTPException, status

from app.modules.audit.service import AuditLogService
from app.modules.users.models import User
from app.modules.workers.models import CameraAssignment, Worker, WorkerStatus
from app.modules.workers.repository import WorkerRepository
from app.modules.workers.schemas import (
    WorkerHeartbeatLive,
    WorkerRead,
    WorkerRegisterRequest,
    WorkerUpdateRequest,
)


def parse_heartbeat_hash(raw: dict) -> WorkerHeartbeatLive | None:
    if not raw:
        return None
    return WorkerHeartbeatLive(
        running_cameras=int(raw.get("running_cameras", 0)),
        vram_used_mb=int(raw.get("vram_used_mb", 0)),
        vram_total_mb=int(raw.get("vram_total_mb", 0)),
        cpu_pct=float(raw.get("cpu_pct", 0.0)),
        status=str(raw.get("status", "online")),
    )


class WorkerService:
    def __init__(
        self, repo: WorkerRepository, audit: AuditLogService, redis=None
    ) -> None:
        self.repo = repo
        self.audit = audit
        self.redis = redis

    async def register_worker(
        self, payload: WorkerRegisterRequest, actor: User
    ) -> WorkerRead:
        existing = await self.repo.get_by_name(payload.name)
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Worker '{payload.name}' sudah terdaftar.",
            )

        worker = Worker(
            name=payload.name.strip(),
            gpu_name=payload.gpu_name.strip(),
            vram_total_mb=payload.vram_total_mb,
            max_cameras=payload.max_cameras,
            priority=payload.priority,
            status=WorkerStatus.OFFLINE,
        )
        await self.repo.create(worker)
        await self.audit.record(
            actor=actor,
            action="worker.register",
            target_type="worker",
            target_id=worker.id,
            diff={
                "name": worker.name,
                "gpu_name": worker.gpu_name,
                "max_cameras": worker.max_cameras,
                "priority": worker.priority,
            },
        )
        await self.repo.commit()
        await self.repo.refresh(worker)
        return await self._to_read(worker)

    async def list_workers(self) -> list[WorkerRead]:
        workers = await self.repo.list_workers()
        return [await self._to_read(w) for w in workers]

    async def update_worker(
        self, worker_id: uuid.UUID, payload: WorkerUpdateRequest, actor: User
    ) -> WorkerRead:
        worker = await self.repo.get_by_id(worker_id)
        if worker is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Worker tidak ditemukan.",
            )

        diff: dict = {}
        for field in ("max_cameras", "priority", "status"):
            val = getattr(payload, field)
            if val is not None and getattr(worker, field) != val:
                diff[field] = {"old": str(getattr(worker, field)), "new": str(val)}
                setattr(worker, field, val)

        if diff:
            await self.audit.record(
                actor=actor,
                action="worker.update",
                target_type="worker",
                target_id=worker.id,
                reason=payload.reason,
                diff=diff,
            )
            await self.repo.commit()
            await self.repo.refresh(worker)
        return await self._to_read(worker)

    async def list_assignments(
        self, *, active_only: bool = False
    ) -> list[CameraAssignment]:
        return await self.repo.list_assignments(active_only=active_only)

    async def _to_read(self, worker: Worker) -> WorkerRead:
        live: WorkerHeartbeatLive | None = None
        if self.redis is not None:
            try:
                raw = await self.redis.hgetall(f"worker:{worker.id}:hb")
                live = parse_heartbeat_hash(raw)
            except Exception:
                live = None

        return WorkerRead(
            id=worker.id,
            name=worker.name,
            gpu_name=worker.gpu_name,
            vram_total_mb=worker.vram_total_mb,
            max_cameras=worker.max_cameras,
            priority=worker.priority,
            status=worker.status,
            last_heartbeat_at=worker.last_heartbeat_at,
            live=live,
        )
