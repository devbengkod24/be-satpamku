import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cameras.models import Camera
from app.modules.events.models import AlarmLabel, Event


class EventRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create(self, event: Event) -> Event:
        self.db.add(event)
        await self.db.flush()
        return event

    async def get_by_id(self, event_id: uuid.UUID) -> Event | None:
        res = await self.db.execute(select(Event).where(Event.id == event_id))
        return res.scalar_one_or_none()

    async def get_camera_owner_id(self, camera_id: uuid.UUID) -> uuid.UUID | None:
        res = await self.db.execute(
            select(Camera.user_id).where(Camera.id == camera_id)
        )
        return res.scalar_one_or_none()

    async def list_by_user(
        self, user_id: uuid.UUID, *, limit: int = 50, offset: int = 0
    ) -> list[Event]:
        stmt = (
            select(Event)
            .join(Camera, Event.camera_id == Camera.id)
            .where(Camera.user_id == user_id)
            .order_by(Event.occurred_at.desc())
            .limit(limit)
            .offset(offset)
        )
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    async def list_for_admin(
        self,
        *,
        unverified_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Event]:
        stmt = (
            select(Event)
            .order_by(Event.occurred_at.desc())
            .limit(limit)
            .offset(offset)
        )
        if unverified_only:
            stmt = stmt.where(Event.verified_label.is_(None))
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    async def list_by_ids(self, event_ids: list[uuid.UUID]) -> list[Event]:
        res = await self.db.execute(select(Event).where(Event.id.in_(event_ids)))
        return list(res.scalars().all())

    async def list_verified_for_export(self) -> list[Event]:
        stmt = (
            select(Event)
            .where(Event.verified_label.is_not(None))
            .order_by(Event.occurred_at.desc())
        )
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    async def commit(self) -> None:
        await self.db.commit()

    async def refresh(self, instance: object) -> None:
        await self.db.refresh(instance)
