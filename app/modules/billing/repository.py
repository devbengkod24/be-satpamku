import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.billing.models import Invoice, InvoiceItem, InvoiceStatus, Payment
from app.modules.cameras.models import Camera, CameraModel
from app.modules.users.models import User, UserRole


class BillingRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_user_cameras_with_models(
        self, user_id: uuid.UUID, camera_ids: list[uuid.UUID]
    ) -> tuple[list[Camera], list[CameraModel]]:
        cam_res = await self.db.execute(
            select(Camera).where(Camera.id.in_(camera_ids), Camera.user_id == user_id)
        )
        cameras = list(cam_res.scalars().all())
        if not cameras:
            return [], []

        cm_res = await self.db.execute(
            select(CameraModel).where(
                CameraModel.camera_id.in_([c.id for c in cameras])
            )
        )
        return cameras, list(cm_res.scalars().all())

    async def create_invoice(
        self, invoice: Invoice, items: list[InvoiceItem]
    ) -> Invoice:
        self.db.add(invoice)
        await self.db.flush()
        for item in items:
            item.invoice_id = invoice.id
            self.db.add(item)
        await self.db.flush()
        return invoice

    async def get_invoice_by_id(self, invoice_id: uuid.UUID) -> Invoice | None:
        res = await self.db.execute(select(Invoice).where(Invoice.id == invoice_id))
        return res.scalar_one_or_none()

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        res = await self.db.execute(select(User).where(User.id == user_id))
        return res.scalar_one_or_none()

    async def list_invoice_items(self, invoice_id: uuid.UUID) -> list[InvoiceItem]:
        res = await self.db.execute(
            select(InvoiceItem).where(InvoiceItem.invoice_id == invoice_id)
        )
        return list(res.scalars().all())

    async def list_invoices_by_user(self, user_id: uuid.UUID) -> list[Invoice]:
        res = await self.db.execute(
            select(Invoice)
            .where(Invoice.user_id == user_id)
            .order_by(Invoice.period_start.desc())
        )
        return list(res.scalars().all())

    async def list_invoices_admin(
        self, *, status_filter: InvoiceStatus | None = None
    ) -> list[Invoice]:
        stmt = select(Invoice).order_by(Invoice.period_start.desc())
        if status_filter is not None:
            stmt = stmt.where(Invoice.status == status_filter)
        res = await self.db.execute(stmt)
        return list(res.scalars().all())

    async def get_camera_models_by_ids(
        self, cm_ids: list[uuid.UUID]
    ) -> list[CameraModel]:
        res = await self.db.execute(
            select(CameraModel).where(CameraModel.id.in_(cm_ids))
        )
        return list(res.scalars().all())

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        res = await self.db.execute(select(User).where(User.id == user_id))
        return res.scalar_one_or_none()

    async def has_paid_invoice(
        self, user_id: uuid.UUID, *, exclude_invoice_id: uuid.UUID | None = None
    ) -> bool:
        stmt = select(func.count(Invoice.id)).where(
            Invoice.user_id == user_id,
            Invoice.status == InvoiceStatus.PAID,
        )
        if exclude_invoice_id is not None:
            stmt = stmt.where(Invoice.id != exclude_invoice_id)
        res = await self.db.execute(stmt)
        return (res.scalar() or 0) > 0

    async def create_payment(self, payment: Payment) -> Payment:
        self.db.add(payment)
        await self.db.flush()
        return payment

    async def list_customer_summaries(self) -> list[dict]:
        users_res = await self.db.execute(
            select(User)
            .where(User.role == UserRole.USER)
            .order_by(User.created_at.desc())
        )
        users = list(users_res.scalars().all())

        cam_counts_res = await self.db.execute(
            select(Camera.user_id, func.count(Camera.id)).group_by(Camera.user_id)
        )
        cam_counts = dict(cam_counts_res.all())

        unpaid_res = await self.db.execute(
            select(Invoice.user_id, func.count(Invoice.id))
            .where(Invoice.status == InvoiceStatus.UNPAID)
            .group_by(Invoice.user_id)
        )
        unpaid_counts = dict(unpaid_res.all())

        return [
            {
                "id": u.id,
                "email": u.email,
                "full_name": u.full_name,
                "is_active": u.is_active,
                "billing_anchor_day": u.billing_anchor_day,
                "camera_count": int(cam_counts.get(u.id, 0)),
                "unpaid_invoice_count": int(unpaid_counts.get(u.id, 0)),
            }
            for u in users
        ]

    async def commit(self) -> None:
        await self.db.commit()

    async def refresh(self, instance: object) -> None:
        await self.db.refresh(instance)
