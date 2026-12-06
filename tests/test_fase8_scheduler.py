import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.infra.provisioner import NoopLocalProvisioner
from app.modules.cameras.models import ApprovalStatus, Camera, CameraModel
from app.modules.detection_models.models import DetectionModel
from app.modules.scheduler.placement import is_within_schedule
from app.modules.scheduler.service import SchedulerService
from app.modules.workers.models import AssignmentState, CameraAssignment, Worker, WorkerStatus


class FakeRedisScheduler:
    def __init__(self) -> None:
        self.hashes: dict[str, dict[str, str]] = {}
        self.streams: dict[str, list[tuple[str, dict]]] = {}

    async def hgetall(self, key: str) -> dict[str, str]:
        return dict(self.hashes.get(key, {}))

    async def xadd(self, stream: str, fields: dict) -> str:
        msg_id = f"{len(self.streams.get(stream, [])) + 1}-0"
        self.streams.setdefault(stream, []).append((msg_id, fields))
        return msg_id

    async def xgroup_create(self, **kwargs) -> None:
        return None

    async def xreadgroup(self, **kwargs) -> list:
        return []

    async def xack(self, *args) -> None:
        return None


class FakeSchedulerRepo:
    def __init__(
        self,
        workers: list[Worker],
        cameras: list[tuple[Camera, list[tuple[CameraModel, DetectionModel]]]],
    ) -> None:
        self.workers = workers
        self.cameras = cameras
        self.assignments: list[CameraAssignment] = []

    async def list_workers(self) -> list[Worker]:
        return sorted(self.workers, key=lambda w: (w.priority, w.name))

    async def list_active_assignments(self) -> list[CameraAssignment]:
        return [
            a
            for a in self.assignments
            if a.state not in (AssignmentState.RELEASED, AssignmentState.FAILED)
        ]

    async def list_eligible_cameras_with_models(
        self, now: datetime
    ) -> list[tuple[Camera, list[tuple[CameraModel, DetectionModel]]]]:
        result = []
        for cam, models in self.cameras:
            if cam.approval_status != ApprovalStatus.APPROVED or not cam.desired_on:
                continue
            valid_models = [
                (cm, dm)
                for cm, dm in models
                if cm.paid_until and cm.paid_until > now and dm.is_active
            ]
            if valid_models:
                result.append((cam, valid_models))
        return result

    async def add_assignment(self, assignment: CameraAssignment) -> CameraAssignment:
        assignment.id = assignment.id or uuid.uuid4()
        assignment.assigned_at = datetime.now(UTC)
        self.assignments.append(assignment)
        return assignment

    async def commit(self) -> None:
        return None


def test_schedule_midnight_crossing() -> None:
    sched = {"hours": "22:00-06:00"}
    assert is_within_schedule(sched, datetime(2026, 12, 6, 23, 30, tzinfo=UTC)) is True
    assert is_within_schedule(sched, datetime(2026, 12, 6, 4, 0, tzinfo=UTC)) is True
    assert is_within_schedule(sched, datetime(2026, 12, 6, 14, 0, tzinfo=UTC)) is False
    assert is_within_schedule({}, datetime(2026, 12, 6, 14, 0, tzinfo=UTC)) is True


def test_scheduler_fill_first_spillover_failover_and_scale_down() -> None:
    now = datetime.now(UTC)
    wb = Worker(
        id=uuid.uuid4(),
        name="worker-b",
        gpu_name="RTX 2050",
        vram_total_mb=8192,
        max_cameras=3,
        priority=1,
        status=WorkerStatus.ONLINE,
    )
    wc = Worker(
        id=uuid.uuid4(),
        name="worker-c",
        gpu_name="RTX 5060",
        vram_total_mb=16384,
        max_cameras=6,
        priority=2,
        status=WorkerStatus.ONLINE,
    )
    dm_vad = DetectionModel(
        id=uuid.uuid4(),
        code="vadclip",
        name="VadCLIP",
        requires_gpu=True,
        vram_cost_mb=800,
        price_per_camera_monthly=Decimal("60000.00"),
        default_config={},
        is_active=True,
    )

    cam_pairs = []
    for i in range(4):
        cam = Camera(
            id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            name=f"Cam {i + 1}",
            rtsp_url_encrypted=b"x",
            approval_status=ApprovalStatus.APPROVED,
            desired_on=True,
            schedule={},
            zone_config={},
            created_at=now,
        )
        cm = CameraModel(
            id=uuid.uuid4(),
            camera_id=cam.id,
            model_id=dm_vad.id,
            config={},
            price_snapshot=Decimal("60000.00"),
            paid_until=now + timedelta(days=30),
        )
        cam_pairs.append((cam, [(cm, dm_vad)]))

    repo = FakeSchedulerRepo([wb, wc], cam_pairs)
    redis = FakeRedisScheduler()
    prov = NoopLocalProvisioner()
    idle_tracker: dict[uuid.UUID, datetime] = {}
    service = SchedulerService(
        repo, redis, provisioner=prov, idle_tracker=idle_tracker  # type: ignore[arg-type]
    )

    # 1. Spillover Fill-First: 3 kamera masuk worker-b, kamera ke-4 otomatis ke worker-c
    s1 = asyncio.run(service.reconcile_once(now=now))
    assert s1.desired_cameras == 4
    assert s1.assigned_now == 4
    assert s1.waiting_capacity == 0
    active_s1 = asyncio.run(repo.list_active_assignments())
    assert sum(1 for a in active_s1 if a.worker_id == wb.id) == 3
    assert sum(1 for a in active_s1 if a.worker_id == wc.id) == 1
    assert len(redis.streams[f"worker:{wb.id}:cmd"]) == 3
    assert len(redis.streams[f"worker:{wc.id}:cmd"]) == 1

    # 2. Failover: worker-b offline -> 3 kamera otomatis dipindah ke worker-c
    wb.status = WorkerStatus.OFFLINE
    s2 = asyncio.run(service.reconcile_once(now=now + timedelta(seconds=10)))
    assert s2.failover_released == 3
    assert s2.assigned_now == 3
    active_s2 = asyncio.run(repo.list_active_assignments())
    assert len(active_s2) == 4
    assert all(a.worker_id == wc.id for a in active_s2)

    # 3. Scale-down: semua kamera dimatikan -> STOP_CAMERA dikirim -> setelah grace, worker-c jadi IDLE
    for cam, _ in cam_pairs:
        cam.desired_on = False
    s3 = asyncio.run(service.reconcile_once(now=now + timedelta(seconds=20)))
    assert s3.stopped_now == 4
    assert s3.idled_workers == 0
    stop_cmds = [
        f["action"]
        for _, f in redis.streams[f"worker:{wc.id}:cmd"]
        if f["action"] == "STOP_CAMERA"
    ]
    assert len(stop_cmds) == 4

    s4 = asyncio.run(service.reconcile_once(now=now + timedelta(seconds=200)))
    assert s4.idled_workers == 1
    assert wc.status == WorkerStatus.IDLE
    assert "worker-c" in prov.stopped
    payload_first = json.loads(redis.streams[f"worker:{wb.id}:cmd"][0][1]["payload"])
    assert "stream_path" in payload_first
