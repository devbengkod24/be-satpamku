import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import get_current_user, require_roles
from app.modules.audit.repository import AuditLogRepository
from app.modules.audit.service import AuditLogService
from app.modules.billing.models import InvoiceStatus, Payment
from app.modules.billing.repository import BillingRepository
from app.modules.billing.schemas import (
    CheckoutRequest,
    CustomerSummaryRead,
    InvoiceRead,
    ManualPayRequest,
    PaymentRead,
    QuoteRequest,
    QuoteResponse,
)
from app.modules.billing.service import BillingService
from app.modules.users.models import User, UserRole

router = APIRouter(tags=["billing"])


def _get_service(db: AsyncSession = Depends(get_db)) -> BillingService:
    return BillingService(
        BillingRepository(db),
        AuditLogService(AuditLogRepository(db)),
    )


@router.post("/billing/quote", response_model=QuoteResponse)
async def quote_billing(
    payload: QuoteRequest,
    current_user: User = Depends(get_current_user),
    service: BillingService = Depends(_get_service),
) -> QuoteResponse:
    return await service.quote(payload.camera_ids, payload.months, current_user)


@router.post("/billing/checkout", response_model=InvoiceRead, status_code=status.HTTP_201_CREATED)
async def checkout_billing(
    payload: CheckoutRequest,
    current_user: User = Depends(get_current_user),
    service: BillingService = Depends(_get_service),
) -> InvoiceRead:
    return await service.checkout(payload.camera_ids, payload.months, current_user)


@router.get("/billing/invoices", response_model=list[InvoiceRead])
async def list_my_invoices(
    current_user: User = Depends(get_current_user),
    service: BillingService = Depends(_get_service),
) -> list[InvoiceRead]:
    return await service.list_user_invoices(current_user)


@router.get("/billing/invoices/{invoice_id}", response_model=InvoiceRead)
async def get_my_invoice(
    invoice_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    service: BillingService = Depends(_get_service),
) -> InvoiceRead:
    return await service.get_user_invoice(invoice_id, current_user)


@router.post("/billing/invoices/{invoice_id}/mock-pay", response_model=PaymentRead)
async def mock_pay_invoice(
    invoice_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    service: BillingService = Depends(_get_service),
) -> Payment:
    return await service.mock_pay(invoice_id, current_user)


@router.post("/billing/webhook/{provider}")
async def payment_webhook(provider: str) -> dict:
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=f"Webhook payment provider '{provider}' belum diaktifkan di mode prototype.",
    )


@router.get("/admin/invoices", response_model=list[InvoiceRead])
async def list_invoices_admin(
    status_filter: InvoiceStatus | None = Query(default=None, alias="status"),
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: BillingService = Depends(_get_service),
) -> list[InvoiceRead]:
    return await service.list_admin_invoices(status_filter)


@router.post("/admin/invoices/{invoice_id}/manual-pay", response_model=PaymentRead)
async def manual_pay_invoice(
    invoice_id: uuid.UUID,
    payload: ManualPayRequest,
    actor: User = Depends(require_roles(UserRole.SUPER_ADMIN)),
    service: BillingService = Depends(_get_service),
) -> Payment:
    return await service.manual_pay(invoice_id, payload.reason, actor)


@router.get("/admin/customers", response_model=list[CustomerSummaryRead])
async def list_customers_admin(
    _: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    service: BillingService = Depends(_get_service),
) -> list[CustomerSummaryRead]:
    return await service.list_customers()
