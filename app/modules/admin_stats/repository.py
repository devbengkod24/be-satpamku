from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.billing.models import Invoice, InvoiceStatus
from app.modules.cameras.models import Camera
from app.modules.events.models import AlarmLabel, Event
from app.modules.users.models import User, UserRole
from app.modules.workers.models import Worker


class AdminStatsRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def fetch_stats(self) -> dict:
        total_users = await self.db.scalar(
            select(func.count(User.id)).where(User.role == UserRole.USER)
        )
        active_users = await self.db.scalar(
            select(func.count(User.id)).where(
                User.role == UserRole.USER, User.is_active.is_(True)
            )
        )

        cam_rows = (
            await self.db.execute(
                select(Camera.approval_status, func.count(Camera.id)).group_by(
                    Camera.approval_status
                )
            )
        ).all()
        cameras_by_status = {status.value: int(cnt) for status, cnt in cam_rows}

        total_revenue = await self.db.scalar(
            select(func.coalesce(func.sum(Invoice.total), 0)).where(
                Invoice.status == InvoiceStatus.PAID
            )
        )
        unpaid_count = await self.db.scalar(
            select(func.count(Invoice.id)).where(
                Invoice.status == InvoiceStatus.UNPAID
            )
        )

        today_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        events_today = await self.db.scalar(
            select(func.count(Event.id)).where(Event.occurred_at >= today_start)
        )
        events_false = await self.db.scalar(
            select(func.count(Event.id)).where(
                Event.verified_label == AlarmLabel.FALSE_ALARM
            )
        )

        worker_rows = (
            await self.db.execute(
                select(Worker.status, func.count(Worker.id)).group_by(Worker.status)
            )
        ).all()
        workers_by_status = {status.value: int(cnt) for status, cnt in worker_rows}

        return {
            "total_users": int(total_users or 0),
            "active_users": int(active_users or 0),
            "cameras_by_status": cameras_by_status,
            "total_revenue_paid": Decimal(str(total_revenue or 0)),
            "unpaid_invoices_count": int(unpaid_count or 0),
            "events_today": int(events_today or 0),
            "events_false_alarm": int(events_false or 0),
            "workers_by_status": workers_by_status,
        }
