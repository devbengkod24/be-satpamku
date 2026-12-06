import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cameras.models import (
    ApprovalStatus,
    Camera,
    CameraModel,
    DetectorProposal,
)


class CameraRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create(self, camera: Camera) -> Camera:
        self.db.add(camera)
        await self.db.flush()
        return camera

    async def get_by_id(self, camera_id: uuid.UUID) -> Camera | None:
        result = await self.db.execute(select(Camera).where(Camera.id == camera_id))
        return result.scalar_one_or_none()

    async def list_by_user(self, user_id: uuid.UUID) -> list[Camera]:
        stmt = (
            select(Camera)
            .where(Camera.user_id == user_id)
            .order_by(Camera.created_at.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def list_for_admin(
        self, *, approval_status: ApprovalStatus | None = None
    ) -> list[Camera]:
        stmt = select(Camera).order_by(Camera.created_at.desc())
        if approval_status is not None:
            stmt = stmt.where(Camera.approval_status == approval_status)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def delete(self, camera: Camera) -> None:
        await self.db.delete(camera)
        await self.db.flush()

    async def list_camera_models(self, camera_id: uuid.UUID) -> list[CameraModel]:
        result = await self.db.execute(
            select(CameraModel).where(CameraModel.camera_id == camera_id)
        )
        return list(result.scalars().all())

    async def replace_camera_models(
        self, camera_id: uuid.UUID, items: list[CameraModel]
    ) -> list[CameraModel]:
        await self.db.execute(
            delete(CameraModel).where(CameraModel.camera_id == camera_id)
        )
        for item in items:
            self.db.add(item)
        await self.db.flush()
        return items

    async def add_camera_model(self, item: CameraModel) -> CameraModel:
        self.db.add(item)
        await self.db.flush()
        return item

    async def create_proposal(self, proposal: DetectorProposal) -> DetectorProposal:
        self.db.add(proposal)
        await self.db.flush()
        return proposal

    async def get_proposal_by_id(
        self, proposal_id: uuid.UUID
    ) -> DetectorProposal | None:
        result = await self.db.execute(
            select(DetectorProposal).where(DetectorProposal.id == proposal_id)
        )
        return result.scalar_one_or_none()

    async def list_proposals_by_camera(
        self, camera_id: uuid.UUID
    ) -> list[DetectorProposal]:
        stmt = (
            select(DetectorProposal)
            .where(DetectorProposal.camera_id == camera_id)
            .order_by(DetectorProposal.created_at.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def commit(self) -> None:
        await self.db.commit()

    async def refresh(self, instance: object) -> None:
        await self.db.refresh(instance)
