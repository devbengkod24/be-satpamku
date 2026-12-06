import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.billing.models import DunningStage, InvoiceStatus, PaymentStatus


class QuoteRequest(BaseModel):
    camera_ids: list[uuid.UUID] = Field(min_length=1)
    months: int = Field(default=1, ge=1, le=12)


class QuoteLineItem(BaseModel):
    camera_id: uuid.UUID
    camera_model_id: uuid.UUID
    model_id: uuid.UUID
    unit_price: Decimal
    months: int
    subtotal: Decimal


class QuoteResponse(BaseModel):
    months: int
    base_fee: Decimal
    total: Decimal
    items: list[QuoteLineItem]


class CheckoutRequest(BaseModel):
    camera_ids: list[uuid.UUID] = Field(min_length=1)
    months: int = Field(default=1, ge=1, le=12)


class InvoiceItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    camera_model_id: uuid.UUID
    unit_price: Decimal
    is_prorata: bool
    prorata_days: int | None
    months: int


class InvoiceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    total: Decimal
    status: InvoiceStatus
    dunning_stage: DunningStage
    period_start: datetime
    period_end: datetime
    items: list[InvoiceItemRead] = Field(default_factory=list)


class PaymentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    invoice_id: uuid.UUID
    provider: str
    provider_ref: str | None
    status: PaymentStatus
    created_at: datetime


class ManualPayRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class CustomerSummaryRead(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    billing_anchor_day: int
    camera_count: int
    unpaid_invoice_count: int
