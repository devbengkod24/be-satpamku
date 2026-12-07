import asyncio
import uuid
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from app.core.deps import get_current_user
from app.main import app
from app.modules.audit.models import AuditLog
from app.modules.audit.service import AuditLogService
from app.modules.users.models import User, UserRole
from app.modules.workers.heartbeat import sync_worker_heartbeats_once
from app.modules.workers.models import CameraAssignment, Worker, WorkerStatus
from app.modules.workers.router import _get_service as _get_worker_service
from app.modules.workers.service import WorkerService


class FakeAuditRepo:
    def __init__(self) -> None:
        self.logs: list[AuditLog] = []

    async def create(self, entry: AuditLog) -> AuditLog:
        entry.id = entry.id or uuid.uuid4()
        entry.created_at = datetime.now(UTC)
        self.logs.append(entry)
        return entry


class FakeRedis:
    def __init__(self) -> None:
        self.hashes: dict[str, dict[str, str]] = {}

    async def hgetall(self, key: str) -> dict[str, str]:
        return dict(self.hashes.get(key, {}))


class FakeWorkerRepo:
    def __init__(self) -> None:
        self.workers: dict[uuid.UUID, Worker] = {}
        self.assignments: list[CameraAssignment] = []

    async def list_workers(self) -> list[Worker]:
        return sorted(self.workers.values(), key=lambda w: (w.priority, w.name))

    async def get_by_id(self, worker_id: uuid.UUID) -> Worker | None:
        return self.workers.get(worker_id)

    async def get_by_name(self, name: str) -> Worker | None:
        return next(
            (w for w in self.workers.values() if w.name == name.strip()), None
        )

    async def create(self, worker: Worker) -> Worker:
        worker.id = worker.id or uuid.uuid4()
        self.workers[worker.id] = worker
        return worker

    async def list_assignments(
        self, *, active_only: bool = False
    ) -> list[CameraAssignment]:
        return self.assignments

    async def commit(self) -> None:
        return None

    async def refresh(self, instance: object) -> None:
        return None


def test_worker_registry_heartbeat_and_offline_transition() -> None:
    repo = FakeWorkerRepo()
    audit_repo = FakeAuditRepo()
    fake_redis = FakeRedis()
    service = WorkerService(
        repo,  # type: ignore[arg-type]
        AuditLogService(audit_repo),  # type: ignore[arg-type]
        redis=fake_redis,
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
    normal_user = User(
        id=uuid.uuid4(),
        email="user@satpamku.id",
        password_hash="x",
        full_name="User",
        role=UserRole.USER,
        billing_anchor_day=1,
        is_active=True,
        created_at=datetime.now(UTC),
    )

    current = {"user": admin_ops}
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    app.dependency_overrides[_get_worker_service] = lambda: service

    try:
        client = TestClient(app)

        # 1. Daftar worker-b (IdeaPad) & worker-c (Legion)
        r_b = client.post(
            "/api/v1/admin/workers",
            json={
                "name": "worker-b",
                "gpu_name": "RTX 2050",
                "vram_total_mb": 4096,
                "max_cameras": 3,
                "priority": 1,
            },
        )
        assert r_b.status_code == 201
        wb_id = r_b.json()["id"]
        assert r_b.json()["status"] == "offline"

        r_c = client.post(
            "/api/v1/admin/workers",
            json={
                "name": "worker-c",
                "gpu_name": "RTX 5060",
                "vram_total_mb": 8192,
                "max_cameras": 6,
                "priority": 2,
            },
        )
        assert r_c.status_code == 201

        # 2. Duplikat nama ditolak (409) & user biasa ditolak (403)
        dup = client.post(
            "/api/v1/admin/workers",
            json={
                "name": "worker-b",
                "gpu_name": "RTX 2050",
                "vram_total_mb": 4096,
                "max_cameras": 3,
                "priority": 1,
            },
        )
        assert dup.status_code == 409

        current["user"] = normal_user
        assert client.get("/api/v1/admin/workers").status_code == 403
        current["user"] = admin_ops

        # 3. Simulasi heartbeat worker-b masuk ke Redis -> jadi online & live metrics tampil
        fake_redis.hashes[f"worker:{wb_id}:hb"] = {
            "running_cameras": "2",
            "vram_used_mb": "1800",
            "vram_total_mb": "4096",
            "cpu_pct": "31.5",
            "status": "online",
        }
        asyncio.run(sync_worker_heartbeats_once(repo, fake_redis))  # type: ignore[arg-type]

        workers = client.get("/api/v1/admin/workers").json()
        wb = next(w for w in workers if w["name"] == "worker-b")
        assert wb["status"] == "online"
        assert wb["live"]["running_cameras"] == 2
        assert wb["live"]["vram_used_mb"] == 1800

        # 4. Simulasi heartbeat TTL 15 detik habis -> worker-b otomatis jadi offline
        fake_redis.hashes.pop(f"worker:{wb_id}:hb")
        asyncio.run(sync_worker_heartbeats_once(repo, fake_redis))  # type: ignore[arg-type]

        workers_after = client.get("/api/v1/admin/workers").json()
        wb_after = next(w for w in workers_after if w["name"] == "worker-b")
        assert wb_after["status"] == "offline"
        assert wb_after["live"] is None
        assert any(a.action == "worker.register" for a in audit_repo.logs)
    finally:
        app.dependency_overrides.clear()
