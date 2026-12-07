import asyncio
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi.testclient import TestClient

from app.core.deps import get_current_user
from app.main import app
from app.modules.admin_stats.schemas import AdminStatsResponse
from app.modules.audit.models import AuditLog
from app.modules.audit.service import AuditLogService
from app.modules.events.models import AlarmLabel, Event
from app.modules.events.router import _get_service as _get_event_service
from app.modules.events.service import EventService
from app.modules.events.ws_manager import AlarmConnectionManager
from app.modules.users.models import User, UserRole


class FakeAuditRepo:
    def __init__(self) -> None:
        self.logs: list[AuditLog] = []

    async def create(self, entry: AuditLog) -> AuditLog:
        entry.id = entry.id or uuid.uuid4()
        entry.created_at = datetime.now(UTC)
        self.logs.append(entry)
        return entry


class FakeStorage:
    def get_presigned_url(self, object_key: str | None, *, expires_minutes: int = 15) -> str | None:
        if not object_key:
            return None
        return f"http://minio.local/{object_key}?exp={expires_minutes}"


class FakeEventRepo:
    def __init__(self, camera_owners: dict[uuid.UUID, uuid.UUID]) -> None:
        self.camera_owners = camera_owners
        self.events: dict[uuid.UUID, Event] = {}

    async def create(self, event: Event) -> Event:
        event.id = event.id or uuid.uuid4()
        self.events[event.id] = event
        return event

    async def get_by_id(self, event_id: uuid.UUID) -> Event | None:
        return self.events.get(event_id)

    async def get_camera_owner_id(self, camera_id: uuid.UUID) -> uuid.UUID | None:
        return self.camera_owners.get(camera_id)

    async def list_by_user(
        self, user_id: uuid.UUID, *, limit: int = 50, offset: int = 0
    ) -> list[Event]:
        return [
            e
            for e in self.events.values()
            if self.camera_owners.get(e.camera_id) == user_id
        ][offset : offset + limit]

    async def list_for_admin(
        self, *, unverified_only: bool = False, limit: int = 50, offset: int = 0
    ) -> list[Event]:
        items = list(self.events.values())
        if unverified_only:
            items = [e for e in items if e.verified_label is None]
        return items[offset : offset + limit]

    async def list_by_ids(self, event_ids: list[uuid.UUID]) -> list[Event]:
        return [e for e in self.events.values() if e.id in event_ids]

    async def list_verified_for_export(self) -> list[Event]:
        return [e for e in self.events.values() if e.verified_label is not None]

    async def commit(self) -> None:
        return None

    async def refresh(self, instance: object) -> None:
        return None


def test_admin_stats_schema() -> None:
    stats = AdminStatsResponse(
        total_users=5,
        active_users=4,
        cameras_by_status={"approved": 3, "pending": 1},
        total_revenue_paid=Decimal("150000.00"),
        unpaid_invoices_count=1,
        events_today=2,
        events_false_alarm=0,
        workers_by_status={"online": 2},
    )
    assert stats.total_users == 5


def test_event_ingest_ws_routing_and_separated_hitl() -> None:
    owner = User(
        id=uuid.uuid4(),
        email="owner@satpamku.id",
        password_hash="x",
        full_name="Owner",
        role=UserRole.USER,
        billing_anchor_day=1,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    other_user = User(
        id=uuid.uuid4(),
        email="other@satpamku.id",
        password_hash="x",
        full_name="Other",
        role=UserRole.USER,
        billing_anchor_day=1,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    admin_ops = User(
        id=uuid.uuid4(),
        email="ops@satpamku.id",
        password_hash="x",
        full_name="Admin Ops",
        role=UserRole.ADMIN_OPS,
        billing_anchor_day=1,
        is_active=True,
        created_at=datetime.now(UTC),
    )

    cam_id = uuid.uuid4()
    repo = FakeEventRepo({cam_id: owner.id})
    audit_repo = FakeAuditRepo()

    class DummyWS:
        def __init__(self) -> None:
            self.sent: list[dict] = []

        async def accept(self) -> None:
            return None

        async def send_json(self, data: dict) -> None:
            self.sent.append(data)

    ws_mgr = AlarmConnectionManager()
    ws_owner = DummyWS()
    ws_other = DummyWS()
    ws_ops = DummyWS()

    asyncio.run(ws_mgr.connect(ws_owner, owner.id, UserRole.USER))  # type: ignore[arg-type]
    asyncio.run(ws_mgr.connect(ws_other, other_user.id, UserRole.USER))  # type: ignore[arg-type]
    asyncio.run(ws_mgr.connect(ws_ops, admin_ops.id, UserRole.ADMIN_OPS))  # type: ignore[arg-type]

    service = EventService(
        repo,  # type: ignore[arg-type]
        AuditLogService(audit_repo),  # type: ignore[arg-type]
        FakeStorage(),
        ws_manager=ws_mgr,
    )

    ingested = asyncio.run(
        service.ingest_alarm_payload(
            {
                "camera_id": str(cam_id),
                "trigger_source": "zone_guard",
                "predicted_class": "Burglary",
                "peak_score": "0.91",
                "suspect_track_id": "4",
                "clip_key": "events/clip.mp4",
                "snapshot_key": "events/snap.jpg",
            }
        )
    )
    assert ingested is not None
    assert ingested.clip_url == "http://minio.local/events/clip.mp4?exp=15"
    assert len(ws_owner.sent) == 1
    assert len(ws_ops.sent) == 1
    assert len(ws_other.sent) == 0

    current = {"user": owner}
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    app.dependency_overrides[_get_event_service] = lambda: service

    try:
        client = TestClient(app)
        ev_id = str(ingested.id)

        # 1. Owner hanya bisa isi user_feedback, tidak menyentuh verified_label
        fb_res = client.patch(
            f"/api/v1/events/{ev_id}/feedback",
            json={"feedback": "false_alarm"},
        )
        assert fb_res.status_code == 200
        assert fb_res.json()["user_feedback"] == "false_alarm"
        assert fb_res.json()["verified_label"] is None

        # 2. User biasa ditolak di endpoint validasi admin
        assert (
            client.patch(
                f"/api/v1/admin/events/{ev_id}/verify",
                json={"verified_label": "true_alarm"},
            ).status_code
            == 403
        )
        assert client.get("/api/v1/admin/events/export-csv").status_code == 403

        # 3. Admin Ops validasi resmi & ekspor labels.csv
        current["user"] = admin_ops
        ver_res = client.patch(
            f"/api/v1/admin/events/{ev_id}/verify",
            json={
                "verified_label": "true_alarm",
                "true_class": "Burglary",
                "true_suspect_track_id": 4,
                "reason": "Terlihat memanjat pagar",
            },
        )
        assert ver_res.status_code == 200
        assert ver_res.json()["verified_label"] == "true_alarm"
        assert ver_res.json()["true_suspect_track_id"] == 4
        assert any(a.action == "event.verify" for a in audit_repo.logs)

        csv_res = client.get("/api/v1/admin/events/export-csv")
        assert csv_res.status_code == 200
        assert "Burglary" in csv_res.text
        assert "true_alarm" in csv_res.text
    finally:
        app.dependency_overrides.clear()
