import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import HTTPException, status

from app.core.config import get_settings
from app.modules.audit.service import AuditLogService
from app.modules.billing.models import (
    DunningStage,
    Invoice,
    InvoiceItem,
    InvoiceStatus,
    Payment,
    PaymentStatus,
)
from app.modules.billing.repository import BillingRepository
from app.modules.billing.schemas import (
    CustomerSummaryRead,
    InvoiceItemRead,
    InvoiceRead,
    QuoteLineItem,
    QuoteResponse,
)
from app.modules.cameras.models import CameraModel
from app.modules.users.models import User


class PricingService:
    @staticmethod
    def calculate_quote(
        camera_models: list[CameraModel],
        *,
        months: int,
        base_fee_per_camera: Decimal = Decimal("0.00"),
        camera_count: int = 0,
    ) -> QuoteResponse:
        items: list[QuoteLineItem] = []
        models_total = Decimal("0.00")

        for cm in camera_models:
            subtotal = cm.price_snapshot * months
            models_total += subtotal
            items.append(
                QuoteLineItem(
                    camera_id=cm.camera_id,
                    camera_model_id=cm.id,
                    model_id=cm.model_id,
                    unit_price=cm.price_snapshot,
                    months=months,
                    subtotal=subtotal,
                )
            )

        base_total = base_fee_per_camera * camera_count * months
        return QuoteResponse(
            months=months,
            base_fee=base_total,
            total=models_total + base_total,
            items=items,
        )


class BillingService:
    def __init__(self, repo: BillingRepository, audit: AuditLogService) -> None:
        self.repo = repo
        self.audit = audit

    async def quote(
        self, camera_ids: list[uuid.UUID], months: int, user: User
    ) -> QuoteResponse:
        unique_ids = list(dict.fromkeys(camera_ids))
        cameras, cam_models = await self.repo.get_user_cameras_with_models(
            user.id, unique_ids
        )
        if len(cameras) != len(unique_ids):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Sebagian kamera tidak ditemukan atau bukan milik Anda.",
            )
        if not cam_models:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Pilih minimal satu model deteksi pada kamera sebelum menghitung harga.",
            )
        return PricingService.calculate_quote(
            cam_models, months=months, camera_count=len(cameras)
        )

    async def checkout(
        self, camera_ids: list[uuid.UUID], months: int, user: User
    ) -> InvoiceRead:
        quote = await self.quote(camera_ids, months, user)
        now = datetime.now(UTC)
        invoice = Invoice(
            user_id=user.id,
            total=quote.total,
            status=InvoiceStatus.UNPAID,
            dunning_stage=DunningStage.NONE,
            period_start=now,
            period_end=now + timedelta(days=30 * months),
        )
        items = [
            InvoiceItem(
                camera_model_id=line.camera_model_id,
                unit_price=line.unit_price,
                is_prorata=False,
                prorata_days=None,
                months=months,
            )
            for line in quote.items
        ]
        await self.repo.create_invoice(invoice, items)
        await self.repo.commit()
        await self.repo.refresh(invoice)
        saved_items = await self.repo.list_invoice_items(invoice.id)
        return self._to_invoice_read(invoice, saved_items)

    async def mock_pay(self, invoice_id: uuid.UUID, user: User) -> Payment:
        if get_settings().PAYMENT_PROVIDER != "mock":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Mock payment hanya aktif saat PAYMENT_PROVIDER=mock.",
            )

        invoice = await self._get_invoice_or_404(invoice_id)
        if invoice.user_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda tidak memiliki akses ke invoice ini.",
            )
        return await self._settle_invoice(
            invoice,
            provider="mock",
            provider_ref=f"mock-{uuid.uuid4().hex[:12]}",
            raw_payload={"mode": "mock"},
        )

    async def manual_pay(
        self, invoice_id: uuid.UUID, reason: str, actor: User
    ) -> Payment:
        invoice = await self._get_invoice_or_404(invoice_id)
        payment = await self._settle_invoice(
            invoice,
            provider="manual",
            provider_ref=f"manual-{actor.id}",
            raw_payload={"reason": reason, "approved_by": str(actor.id)},
            commit_now=False,
        )
        await self.audit.record(
            actor=actor,
            action="billing.manual_pay",
            target_type="invoice",
            target_id=invoice.id,
            reason=reason,
            diff={"total": str(invoice.total), "status": InvoiceStatus.PAID.value},
        )
        await self.repo.commit()
        await self.repo.refresh(payment)
        return payment

    async def list_user_invoices(self, user: User) -> list[InvoiceRead]:
        invoices = await self.repo.list_invoices_by_user(user.id)
        result: list[InvoiceRead] = []
        for inv in invoices:
            items = await self.repo.list_invoice_items(inv.id)
            result.append(self._to_invoice_read(inv, items))
        return result

    async def get_user_invoice(self, invoice_id: uuid.UUID, user: User) -> InvoiceRead:
        invoice = await self._get_invoice_or_404(invoice_id)
        if invoice.user_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda tidak memiliki akses ke invoice ini.",
            )
        items = await self.repo.list_invoice_items(invoice.id)
        return self._to_invoice_read(invoice, items)

    async def list_admin_invoices(
        self, status_filter: InvoiceStatus | None
    ) -> list[InvoiceRead]:
        invoices = await self.repo.list_invoices_admin(status_filter=status_filter)
        result: list[InvoiceRead] = []
        for inv in invoices:
            items = await self.repo.list_invoice_items(inv.id)
            result.append(self._to_invoice_read(inv, items))
        return result

    async def list_customers(self) -> list[CustomerSummaryRead]:
        rows = await self.repo.list_customer_summaries()
        return [CustomerSummaryRead(**row) for row in rows]

    async def _settle_invoice(
        self,
        invoice: Invoice,
        *,
        provider: str,
        provider_ref: str,
        raw_payload: dict,
        commit_now: bool = True,
    ) -> Payment:
        if invoice.status != InvoiceStatus.UNPAID:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invoice berstatus '{invoice.status.value}' dan tidak dapat dibayar.",
            )

        now = datetime.now(UTC)
        is_first_paid = not await self.repo.has_paid_invoice(
            invoice.user_id, exclude_invoice_id=invoice.id
        )
        if is_first_paid:
            owner = await self.repo.get_user_by_id(invoice.user_id)
            if owner is not None:
                owner.billing_anchor_day = min(now.day, 28)

        invoice.status = InvoiceStatus.PAID
        invoice.dunning_stage = DunningStage.NONE

        inv_items = await self.repo.list_invoice_items(invoice.id)
        cm_ids = [item.camera_model_id for item in inv_items]
        cm_map = {
            cm.id: cm for cm in await self.repo.get_camera_models_by_ids(cm_ids)
        }

        for item in inv_items:
            cm = cm_map.get(item.camera_model_id)
            if cm is None:
                continue
            base_time = cm.paid_until if (cm.paid_until and cm.paid_until > now) else now
            cm.paid_until = base_time + timedelta(days=30 * item.months)

        payment = Payment(
            invoice_id=invoice.id,
            provider=provider,
            provider_ref=provider_ref,
            status=PaymentStatus.SUCCESS,
            raw_payload=raw_payload,
        )
        await self.repo.create_payment(payment)
        if commit_now:
            await self.repo.commit()
            await self.repo.refresh(payment)
        return payment

    async def _get_invoice_or_404(self, invoice_id: uuid.UUID) -> Invoice:
        invoice = await self.repo.get_invoice_by_id(invoice_id)
        if invoice is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invoice tidak ditemukan.",
            )
        return invoice

    @staticmethod
    def _to_invoice_read(invoice: Invoice, items: list[InvoiceItem]) -> InvoiceRead:
        return InvoiceRead(
            id=invoice.id,
            user_id=invoice.user_id,
            total=invoice.total,
            status=invoice.status,
            dunning_stage=invoice.dunning_stage,
            period_start=invoice.period_start,
            period_end=invoice.period_end,
            items=[InvoiceItemRead.model_validate(i) for i in items],
        )
