import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.detection_models.models import DetectionModel


class DetectionModelRepository:

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_models(self, *, active_only: bool = True) -> list[DetectionModel]:
        stmt = select(DetectionModel).order_by(DetectionModel.name.asc())
        if active_only:
            stmt = stmt.where(DetectionModel.is_active.is_(True))
        result = await self.db.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id(self, model_id: uuid.UUID) -> DetectionModel | None:
        result = await self.db.execute(
            select(DetectionModel).where(DetectionModel.id == model_id)
        )
        return result.scalar_one_or_none()

    async def get_by_code(self, code: str) -> DetectionModel | None:
        result = await self.db.execute(
            select(DetectionModel).where(DetectionModel.code == code.strip().lower())
        )
        return result.scalar_one_or_none()

    async def create(self, model: DetectionModel) -> DetectionModel:
        self.db.add(model)
        await self.db.flush()
        return model

    async def commit_and_refresh(self, model: DetectionModel) -> DetectionModel:
        await self.db.commit()
        await self.db.refresh(model)
        return model
