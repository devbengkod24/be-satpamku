import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.workers.models import AssignmentState, CameraAssignment, Worker


class WorkerRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_workers(self) -> list[Worker]:
        res = await self.db.execute(
            select(Worker).order_by(Worker.priority.asc(), Worker.name.asc())
        )
        return list(res.scalars().all())

    async def get_by_id(self, worker_id: uuid.UUID) -> Worker | None:
        res = await self.db.execute(select(Worker).where(Worker.id == worker_id))
        return res.scalar_one_or_none()

    async def get_by_name(self, name: str) -> Worker | None:
        res = await self.db.execute(
            select(Worker).where(Worker.name == name.strip())
        )
        return res.scalar_one_or_none()

    async def create(self, worker: Worker) -> Worker:
        self.db.add(worker)
        await self.db.flush()
        return worker

    async def list_assignments(
        self, *, active_only: bool = False
    ) -> list[CameraAssignment]:
        stmt = select(CameraAssignment).order_by(CameraAssignment.assigned_at.desc())
        if active_only:
            stmt = stmt.where(
                CameraAssignment.state.not_in(
                    [AssignmentState.RELEASED, AssignmentState.FAILED]
                )
            )
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    async def commit(self) -> None:
        await self.db.commit()

    async def refresh(self, instance: object) -> None:
        await self.db.refresh(instance)
