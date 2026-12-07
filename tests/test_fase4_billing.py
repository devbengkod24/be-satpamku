import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from app.core.deps import get_current_user
from app.main import app
from app.modules.audit.models import AuditLog
from app.modules.audit.service import AuditLogService
from app.modules.billing.models import Invoice, InvoiceItem, InvoiceStatus, Payment
from app.modules.billing.router import _get_service as _get_billing_service
from app.modules.billing.service import BillingService, PricingService
from app.modules.cameras.models import ApprovalStatus, Camera, CameraModel
from app.modules.users.models import User, UserRole


class FakeAuditRepo:
    def __init__(self) -> None:
        self.logs: list[AuditLog] = []

    async def create(self, entry: AuditLog) -> AuditLog:
        entry.id = entry.id or uuid.uuid4()
        entry.created_at = datetime.now(UTC)
        self.logs.append(entry)
        return entry


class FakeBillingRepo:
    def __init__(
        self,
        cameras: list[Camera],
        cam_models: list[CameraModel],
        users: list[User] | None = None,
    ) -> None:
        self.cameras = {c.id: c for c in cameras}
        self.cam_models = {cm.id: cm for cm in cam_models}
        self.users = {u.id: u for u in (users or [])}
        self.invoices: dict[uuid.UUID, Invoice] = {}
        self.invoice_items: dict[uuid.UUID, list[InvoiceItem]] = {}
        self.payments: list[Payment] = []

    async def get_user_cameras_with_models(
        self, user_id: uuid.UUID, camera_ids: list[uuid.UUID]
    ) -> tuple[list[Camera], list[CameraModel]]:
        cams = [
            c for c in self.cameras.values() if c.id in camera_ids and c.user_id == user_id
        ]
        cam_id_set = {c.id for c in cams}
        cms = [cm for cm in self.cam_models.values() if cm.camera_id in cam_id_set]
        return cams, cms

    async def create_invoice(
        self, invoice: Invoice, items: list[InvoiceItem]
    ) -> Invoice:
        invoice.id = invoice.id or uuid.uuid4()
        self.invoices[invoice.id] = invoice
        for item in items:
            item.id = item.id or uuid.uuid4()
            item.invoice_id = invoice.id
        self.invoice_items[invoice.id] = list(items)
        return invoice

    async def get_invoice_by_id(self, invoice_id: uuid.UUID) -> Invoice | None:
        return self.invoices.get(invoice_id)

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        return None

    async def list_invoice_items(self, invoice_id: uuid.UUID) -> list[InvoiceItem]:
        return list(self.invoice_items.get(invoice_id, []))

    async def list_invoices_by_user(self, user_id: uuid.UUID) -> list[Invoice]:
        return [i for i in self.invoices.values() if i.user_id == user_id]

    async def list_invoices_admin(
        self, *, status_filter: InvoiceStatus | None = None
    ) -> list[Invoice]:
        items = list(self.invoices.values())
        if status_filter is not None:
            items = [i for i in items if i.status == status_filter]
        return items

    async def get_camera_models_by_ids(
        self, cm_ids: list[uuid.UUID]
    ) -> list[CameraModel]:
        return [cm for cm in self.cam_models.values() if cm.id in cm_ids]

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        return self.users.get(user_id)

    async def has_paid_invoice(
        self, user_id: uuid.UUID, *, exclude_invoice_id: uuid.UUID | None = None
    ) -> bool:
        return any(
            inv.user_id == user_id
            and inv.status == InvoiceStatus.PAID
            and inv.id != exclude_invoice_id
            for inv in self.invoices.values()
        )

    async def create_payment(self, payment: Payment) -> Payment:
        payment.id = payment.id or uuid.uuid4()
        payment.created_at = datetime.now(UTC)
        self.payments.append(payment)
        return payment

    async def list_customer_summaries(self) -> list[dict]:
        return []

    async def commit(self) -> None:
        return None

    async def refresh(self, instance: object) -> None:
        return None


def test_pricing_service_quote_opsi_b() -> None:
    cam_id = uuid.uuid4()
    cms = [
        CameraModel(
            id=uuid.uuid4(),
            camera_id=cam_id,
            model_id=uuid.uuid4(),
            config={},
            price_snapshot=Decimal("60000.00"),
            paid_until=None,
        ),
        CameraModel(
            id=uuid.uuid4(),
            camera_id=cam_id,
            model_id=uuid.uuid4(),
            config={},
            price_snapshot=Decimal("30000.00"),
            paid_until=None,
        ),
    ]
    quote = PricingService.calculate_quote(cms, months=2, camera_count=1)
    assert quote.base_fee == Decimal("0.00")
    assert quote.total == Decimal("180000.00")
    assert len(quote.items) == 2


def test_checkout_mock_pay_and_manual_pay_rbac() -> None:
    user = User(
        id=uuid.uuid4(),
        email="owner@satpamku.id",
        password_hash="x",
        full_name="Owner",
        role=UserRole.USER,
        billing_anchor_day=1,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    admin_ops = User(
        id=uuid.uuid4(),
        email="ops@satpamku.id",
        password_hash="x",
        full_name="Ops",
        role=UserRole.ADMIN_OPS,
        billing_anchor_day=1,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    super_admin = User(
        id=uuid.uuid4(),
        email="super@satpamku.id",
        password_hash="x",
        full_name="Super",
        role=UserRole.SUPER_ADMIN,
        billing_anchor_day=1,
        is_active=True,
        created_at=datetime.now(UTC),
    )

    cam = Camera(
        id=uuid.uuid4(),
        user_id=user.id,
        name="Teras",
        rtsp_url_encrypted=b"enc",
        approval_status=ApprovalStatus.APPROVED,
        desired_on=True,
        schedule={},
        zone_config={},
        created_at=datetime.now(UTC),
    )
    cm = CameraModel(
        id=uuid.uuid4(),
        camera_id=cam.id,
        model_id=uuid.uuid4(),
        config={},
        price_snapshot=Decimal("20000.00"),
        paid_until=None,
    )

    repo = FakeBillingRepo([cam], [cm], [user])
    audit_repo = FakeAuditRepo()
    service = BillingService(repo, AuditLogService(audit_repo))  # type: ignore[arg-type]

    current = {"user": user}
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    app.dependency_overrides[_get_billing_service] = lambda: service

    try:
        client = TestClient(app)

        # 1. Quote & Checkout
        q_res = client.post(
            "/api/v1/billing/quote",
            json={"camera_ids": [str(cam.id)], "months": 1},
        )
        assert q_res.status_code == 200
        assert Decimal(q_res.json()["total"]) == Decimal("20000.00")

        chk_res = client.post(
            "/api/v1/billing/checkout",
            json={"camera_ids": [str(cam.id)], "months": 1},
        )
        assert chk_res.status_code == 201
        inv1_id = chk_res.json()["id"]
        assert chk_res.json()["status"] == "unpaid"

        # 2. Mock pay memperpanjang paid_until +30 hari & kunci billing_anchor_day (Anniversary)
        pay_res = client.post(f"/api/v1/billing/invoices/{inv1_id}/mock-pay")
        assert pay_res.status_code == 200
        assert pay_res.json()["provider"] == "mock"
        assert cm.paid_until is not None
        assert cm.paid_until > datetime.now(UTC) + timedelta(days=29)
        assert user.billing_anchor_day == min(datetime.now(UTC).day, 28)

        # 3. Bayar ulang invoice yang sudah lunas ditolak (400)
        dup_pay = client.post(f"/api/v1/billing/invoices/{inv1_id}/mock-pay")
        assert dup_pay.status_code == 400

        # 4. Checkout invoice ke-2, tes manual-pay hanya untuk super_admin
        chk2 = client.post(
            "/api/v1/billing/checkout",
            json={"camera_ids": [str(cam.id)], "months": 1},
        )
        inv2_id = chk2.json()["id"]

        current["user"] = admin_ops
        assert (
            client.post(
                f"/api/v1/admin/invoices/{inv2_id}/manual-pay",
                json={"reason": "Transfer bank manual"},
            ).status_code
            == 403
        )

        current["user"] = super_admin
        man_res = client.post(
            f"/api/v1/admin/invoices/{inv2_id}/manual-pay",
            json={"reason": "Bukti transfer BCA diverifikasi"},
        )
        assert man_res.status_code == 200
        assert man_res.json()["provider"] == "manual"
        assert any(a.action == "billing.manual_pay" for a in audit_repo.logs)
        assert cm.paid_until > datetime.now(UTC) + timedelta(days=59)
    finally:
        app.dependency_overrides.clear()
