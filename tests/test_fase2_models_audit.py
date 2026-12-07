import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.core.deps import get_current_user
from app.main import app
from app.modules.audit.models import AuditLog
from app.modules.audit.router import _get_audit_service
from app.modules.audit.service import AuditLogService
from app.modules.detection_models.models import DetectionModel
from app.modules.detection_models.router import _get_service as _get_model_service
from app.modules.detection_models.service import DetectionModelService
from app.modules.users.models import User, UserRole


class FakeAuditRepo:
    def __init__(self) -> None:
        self.logs: list[AuditLog] = []

    async def create(self, entry: AuditLog) -> AuditLog:
        entry.id = entry.id or uuid.uuid4()
        entry.created_at = datetime.now(UTC)
        self.logs.append(entry)
        return entry

    async def list_logs(
        self,
        *,
        action: str | None = None,
        target_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AuditLog]:
        items = list(reversed(self.logs))
        if action:
            items = [x for x in items if x.action == action]
        if target_type:
            items = [x for x in items if x.target_type == target_type]
        return items[offset : offset + limit]


class FakeModelRepo:
    def __init__(self) -> None:
        self.items: dict[uuid.UUID, DetectionModel] = {}

    async def list_models(self, *, active_only: bool = True) -> list[DetectionModel]:
        models = list(self.items.values())
        if active_only:
            models = [m for m in models if m.is_active]
        return sorted(models, key=lambda m: m.name)

    async def get_by_id(self, model_id: uuid.UUID) -> DetectionModel | None:
        return self.items.get(model_id)

    async def get_by_code(self, code: str) -> DetectionModel | None:
        norm = code.strip().lower()
        return next((m for m in self.items.values() if m.code == norm), None)

    async def create(self, model: DetectionModel) -> DetectionModel:
        model.id = model.id or uuid.uuid4()
        self.items[model.id] = model
        return model

    async def commit_and_refresh(self, model: DetectionModel) -> DetectionModel:
        return model


def test_detection_models_crud_rbac_and_audit_logs() -> None:
    audit_repo = FakeAuditRepo()
    model_repo = FakeModelRepo()
    audit_service = AuditLogService(audit_repo)  # type: ignore[arg-type]
    model_service = DetectionModelService(model_repo, audit_service)  # type: ignore[arg-type]

    active_role = {"role": UserRole.SUPER_ADMIN}

    async def _mock_user() -> User:
        return User(
            id=uuid.uuid4(),
            email="actor@satpamku.id",
            password_hash="x",
            full_name="Actor",
            role=active_role["role"],
            billing_anchor_day=1,
            is_active=True,
            created_at=datetime.now(UTC),
        )

    app.dependency_overrides[get_current_user] = _mock_user
    app.dependency_overrides[_get_model_service] = lambda: model_service
    app.dependency_overrides[_get_audit_service] = lambda: audit_service

    try:
        client = TestClient(app)

        # 1. Super Admin buat model aktif & model nonaktif
        res_vad = client.post(
            "/api/v1/admin/models",
            json={
                "code": "vadclip",
                "name": "VadCLIP",
                "requires_gpu": True,
                "vram_cost_mb": 1200,
                "price_per_camera_monthly": "60000.00",
                "default_config": {"anomaly_threshold": 0.55},
                "is_active": True,
            },
        )
        assert res_vad.status_code == 201
        vad_id = res_vad.json()["id"]

        res_fire = client.post(
            "/api/v1/admin/models",
            json={
                "code": "fire",
                "name": "Deteksi Kebakaran",
                "requires_gpu": True,
                "vram_cost_mb": 800,
                "price_per_camera_monthly": "25000.00",
                "is_active": False,
            },
        )
        assert res_fire.status_code == 201

        # 2. Tidak boleh self-reference requires_model_id
        self_ref = client.patch(f"/api/v1/admin/models/{vad_id}", json={"requires_model_id": vad_id})
        assert self_ref.status_code == 400

        # 3. Super Admin ubah harga & thresholds -> tercatat di audit log
        upd_price = client.patch(
            f"/api/v1/admin/models/{vad_id}",
            json={"price_per_camera_monthly": "75000.00", "reason": "Penyesuaian server"},
        )
        assert upd_price.status_code == 200
        assert upd_price.json()["price_per_camera_monthly"] == "75000.00"

        upd_thresh = client.patch(
            f"/api/v1/admin/models/{vad_id}/thresholds",
            json={"default_config": {"anomaly_threshold": 0.62}, "reason": "Kurangi false alarm"},
        )
        assert upd_thresh.status_code == 200
        assert upd_thresh.json()["default_config"]["anomaly_threshold"] == 0.62

        # 4. User biasa hanya melihat model aktif & ditolak di endpoint admin
        active_role["role"] = UserRole.USER
        pub_models = client.get("/api/v1/models")
        assert pub_models.status_code == 200
        assert [m["code"] for m in pub_models.json()] == ["vadclip"]

        assert client.get("/api/v1/admin/models").status_code == 403
        assert client.post("/api/v1/admin/models", json={"code": "x", "name": "X", "price_per_camera_monthly": "10"}).status_code == 403
        assert client.get("/api/v1/admin/audit-logs").status_code == 403

        # 5. Admin Ops boleh lihat semua model & audit logs, tapi ditolak mengubah model/harga
        active_role["role"] = UserRole.ADMIN_OPS
        all_models = client.get("/api/v1/admin/models")
        assert all_models.status_code == 200
        assert len(all_models.json()) == 2

        assert client.patch(f"/api/v1/admin/models/{vad_id}", json={"price_per_camera_monthly": "1000.00"}).status_code == 403

        logs_res = client.get("/api/v1/admin/audit-logs")
        assert logs_res.status_code == 200
        actions = [entry["action"] for entry in logs_res.json()]
        assert "model.thresholds_update" in actions
        assert "model.update" in actions
        assert "model.create" in actions
    finally:
        app.dependency_overrides.clear()
