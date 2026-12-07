import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.deps import get_current_user
from app.infra.rtsp_probe import RtspProbeResult, validate_rtsp_url
from app.main import app
from app.modules.audit.models import AuditLog
from app.modules.audit.service import AuditLogService
from app.modules.cameras.models import ApprovalStatus, Camera, CameraModel, DetectorProposal
from app.modules.cameras.router import _get_service as _get_camera_service
from app.modules.cameras.service import CameraService
from app.modules.detection_models.models import DetectionModel
from app.modules.users.models import User, UserRole


class FakeAuditRepo:
    def __init__(self) -> None:
        self.logs: list[AuditLog] = []

    async def create(self, entry: AuditLog) -> AuditLog:
        entry.id = entry.id or uuid.uuid4()
        entry.created_at = datetime.now(UTC)
        self.logs.append(entry)
        return entry


class FakeModelRepo:
    def __init__(self, models: list[DetectionModel]) -> None:
        self.items = {m.id: m for m in models}

    async def get_by_id(self, model_id: uuid.UUID) -> DetectionModel | None:
        return self.items.get(model_id)


class FakeCameraRepo:
    def __init__(self) -> None:
        self.cameras: dict[uuid.UUID, Camera] = {}
        self.cam_models: dict[uuid.UUID, list[CameraModel]] = {}
        self.proposals: dict[uuid.UUID, DetectorProposal] = {}

    async def create(self, camera: Camera) -> Camera:
        camera.id = camera.id or uuid.uuid4()
        camera.created_at = datetime.now(UTC)
        camera.desired_on = True
        self.cameras[camera.id] = camera
        return camera

    async def get_by_id(self, camera_id: uuid.UUID) -> Camera | None:
        return self.cameras.get(camera_id)

    async def list_by_user(self, user_id: uuid.UUID) -> list[Camera]:
        return [c for c in self.cameras.values() if c.user_id == user_id]

    async def list_for_admin(
        self, *, approval_status: ApprovalStatus | None = None
    ) -> list[Camera]:
        items = list(self.cameras.values())
        if approval_status is not None:
            items = [c for c in items if c.approval_status == approval_status]
        return items

    async def delete(self, camera: Camera) -> None:
        self.cameras.pop(camera.id, None)

    async def list_camera_models(self, camera_id: uuid.UUID) -> list[CameraModel]:
        return list(self.cam_models.get(camera_id, []))

    async def replace_camera_models(
        self, camera_id: uuid.UUID, items: list[CameraModel]
    ) -> list[CameraModel]:
        for item in items:
            item.id = item.id or uuid.uuid4()
        self.cam_models[camera_id] = list(items)
        return items

    async def add_camera_model(self, item: CameraModel) -> CameraModel:
        item.id = item.id or uuid.uuid4()
        self.cam_models.setdefault(item.camera_id, []).append(item)
        return item

    async def create_proposal(self, proposal: DetectorProposal) -> DetectorProposal:
        proposal.id = proposal.id or uuid.uuid4()
        proposal.created_at = datetime.now(UTC)
        self.proposals[proposal.id] = proposal
        return proposal

    async def get_proposal_by_id(
        self, proposal_id: uuid.UUID
    ) -> DetectorProposal | None:
        return self.proposals.get(proposal_id)

    async def list_proposals_by_camera(
        self, camera_id: uuid.UUID
    ) -> list[DetectorProposal]:
        return [p for p in self.proposals.values() if p.camera_id == camera_id]

    async def commit(self) -> None:
        return None

    async def refresh(self, instance: object) -> None:
        return None


def test_ssrf_protection_blocks_private_ips() -> None:
    with pytest.raises(HTTPException) as exc1:
        validate_rtsp_url("rtsp://127.0.0.1:554/stream1", allow_private=False)
    assert exc1.value.status_code == 400

    with pytest.raises(HTTPException) as exc2:
        validate_rtsp_url("rtsp://192.168.1.10:554/stream1", allow_private=False)
    assert exc2.value.status_code == 400

    validate_rtsp_url("rtsp://192.168.1.10:554/stream1", allow_private=True)


def test_camera_flow_encryption_dependency_validation_and_proposals(monkeypatch) -> None:
    fernet_key = Fernet.generate_key().decode()
    settings = get_settings()
    monkeypatch.setattr(settings, "RTSP_ENCRYPTION_KEY", fernet_key)

    vad_id = uuid.uuid4()
    suspect_id = uuid.uuid4()
    zone_id = uuid.uuid4()
    models = [
        DetectionModel(
            id=vad_id,
            code="vadclip",
            name="VadCLIP",
            requires_gpu=True,
            vram_cost_mb=1200,
            price_per_camera_monthly=Decimal("60000.00"),
            default_config={"anomaly_threshold": 0.55},
            is_active=True,
        ),
        DetectionModel(
            id=suspect_id,
            code="suspect_attribution",
            name="Tebak Pelaku",
            requires_gpu=True,
            vram_cost_mb=500,
            price_per_camera_monthly=Decimal("30000.00"),
            default_config={},
            requires_model_id=vad_id,
            is_active=True,
        ),
        DetectionModel(
            id=zone_id,
            code="zone_guard",
            name="Zona Pagar",
            requires_gpu=False,
            vram_cost_mb=0,
            price_per_camera_monthly=Decimal("15000.00"),
            default_config={"dwell_seconds": 1.0},
            is_active=True,
        ),
    ]

    async def fake_probe(rtsp_url: str) -> RtspProbeResult:
        assert "rahasia123" in rtsp_url
        return RtspProbeResult(
            reachable=True,
            codec="h264",
            width=1280,
            height=720,
            fps=15.0,
            snapshot_base64="ZmFrZWpwZWc=",
        )

    cam_repo = FakeCameraRepo()
    audit_repo = FakeAuditRepo()
    cam_service = CameraService(
        cam_repo,  # type: ignore[arg-type]
        FakeModelRepo(models),  # type: ignore[arg-type]
        AuditLogService(audit_repo),  # type: ignore[arg-type]
        probe_fn=fake_probe,
    )

    user1 = User(
        id=uuid.uuid4(),
        email="user1@satpamku.id",
        password_hash="x",
        full_name="User 1",
        role=UserRole.USER,
        billing_anchor_day=1,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    user2 = User(
        id=uuid.uuid4(),
        email="user2@satpamku.id",
        password_hash="x",
        full_name="User 2",
        role=UserRole.USER,
        billing_anchor_day=1,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    admin = User(
        id=uuid.uuid4(),
        email="ops@satpamku.id",
        password_hash="x",
        full_name="Admin Ops",
        role=UserRole.ADMIN_OPS,
        billing_anchor_day=1,
        is_active=True,
        created_at=datetime.now(UTC),
    )

    current = {"user": user1}
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    app.dependency_overrides[_get_camera_service] = lambda: cam_service

    try:
        client = TestClient(app)

        # 1. User 1 tambah kamera -> RTSP wajib terenkripsi & tersamarkan di response
        res = client.post(
            "/api/v1/cameras",
            json={
                "name": "Gerbang Depan",
                "rtsp_url": "rtsp://admin:rahasia123@192.168.1.50:554/stream1",
            },
        )
        assert res.status_code == 201
        cam = res.json()
        cam_id = cam["id"]
        assert cam["approval_status"] == "pending"
        assert "rahasia123" not in cam["rtsp_masked"]
        assert "***:***@192.168.1.50:554" in cam["rtsp_masked"]

        # 2. User 2 tidak bisa akses kamera User 1
        current["user"] = user2
        assert client.get(f"/api/v1/cameras/{cam_id}").status_code == 403

        # 3. User 1 pilih suspect_attribution tanpa vadclip -> ditolak (400)
        current["user"] = user1
        bad_models = client.put(
            f"/api/v1/cameras/{cam_id}/models",
            json={"model_ids": [str(suspect_id)]},
        )
        assert bad_models.status_code == 400

        # 4. Pilih vadclip + suspect_attribution -> sukses
        ok_models = client.put(
            f"/api/v1/cameras/{cam_id}/models",
            json={"model_ids": [str(vad_id), str(suspect_id)]},
        )
        assert ok_models.status_code == 200
        assert len(ok_models.json()) == 2

        # 5. Admin Ops tes koneksi (ffprobe + snapshot) & approve
        current["user"] = admin
        test_res = client.post(f"/api/v1/admin/cameras/{cam_id}/test")
        assert test_res.status_code == 200
        assert test_res.json()["reachable"] is True
        assert test_res.json()["codec"] == "h264"
        assert test_res.json()["snapshot_base64"] == "ZmFrZWpwZWc="

        app_res = client.post(
            f"/api/v1/admin/cameras/{cam_id}/approve",
            json={"review_note": "Kamera statis & jelas"},
        )
        assert app_res.status_code == 200
        assert app_res.json()["approval_status"] == "approved"

        # 6. Admin usulkan zone_guard -> User 1 setujui -> zone_guard otomatis masuk camera_models
        prop_res = client.post(
            f"/api/v1/admin/cameras/{cam_id}/proposals",
            json={"model_id": str(zone_id), "reason": "Ada pagar depan rawan panjat"},
        )
        assert prop_res.status_code == 201
        prop_id = prop_res.json()["id"]

        current["user"] = user1
        resp_res = client.post(
            f"/api/v1/cameras/{cam_id}/proposals/{prop_id}/respond",
            json={"decision": "approved"},
        )
        assert resp_res.status_code == 200
        assert resp_res.json()["status"] == "approved"
        assert len(cam_repo.cam_models[uuid.UUID(cam_id)]) == 3
        assert any(log.action == "camera.approve" for log in audit_repo.logs)
    finally:
        app.dependency_overrides.clear()
