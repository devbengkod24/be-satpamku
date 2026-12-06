import json
import uuid
from datetime import UTC, datetime

from app.core.config import get_settings
from app.infra.provisioner import NoopLocalProvisioner, WorkerProvisioner
from app.infra.redis_client import ensure_consumer_group
from app.modules.cameras.models import Camera, CameraModel
from app.modules.detection_models.models import DetectionModel
from app.modules.scheduler.placement import (
    is_within_schedule,
    select_fill_first_worker,
)
from app.modules.scheduler.repository import SchedulerRepository
from app.modules.scheduler.schemas import ReconcileSummary, WaitingCameraRead
from app.modules.workers.models import AssignmentState, CameraAssignment, WorkerStatus

ACK_STREAM = "cmd:ack"
ACK_GROUP = "be-scheduler"


class SchedulerService:
    def __init__(
        self,
        repo: SchedulerRepository,
        redis,
        provisioner: WorkerProvisioner | None = None,
        idle_tracker: dict[uuid.UUID, datetime] | None = None,
    ) -> None:
        self.repo = repo
        self.redis = redis
        self.provisioner = provisioner or NoopLocalProvisioner()
        self.idle_tracker = idle_tracker if idle_tracker is not None else {}

    async def reconcile_once(self, *, now: datetime | None = None) -> ReconcileSummary:
        now = now or datetime.now(UTC)
        workers = await self.repo.list_workers()
        workers_by_id = {w.id: w for w in workers}
        assignments = await self.repo.list_active_assignments()

        await self._consume_acks(assignments)

        failover_released = 0
        for asg in list(assignments):
            worker = workers_by_id.get(asg.worker_id)
            if worker is None or worker.status == WorkerStatus.OFFLINE:
                asg.state = AssignmentState.RELEASED
                asg.reason = "worker_offline"
                asg.released_at = now
                failover_released += 1
                assignments.remove(asg)

        eligible_pairs = await self.repo.list_eligible_cameras_with_models(now)
        desired_map: dict[uuid.UUID, tuple[Camera, list[tuple[CameraModel, DetectionModel]]]] = {}
        for cam, models in eligible_pairs:
            if is_within_schedule(cam.schedule, now):
                desired_map[cam.id] = (cam, models)

        stopped_now = 0
        active_by_camera: dict[uuid.UUID, CameraAssignment] = {}
        for asg in list(assignments):
            if asg.camera_id not in desired_map:
                await self._push_command(
                    asg.worker_id,
                    "STOP_CAMERA",
                    {"camera_id": str(asg.camera_id)},
                )
                asg.state = AssignmentState.RELEASED
                asg.reason = "desired_off_or_expired"
                asg.released_at = now
                stopped_now += 1
                assignments.remove(asg)
            else:
                active_by_camera[asg.camera_id] = asg

        active_counts: dict[uuid.UUID, int] = {}
        for asg in assignments:
            active_counts[asg.worker_id] = active_counts.get(asg.worker_id, 0) + 1

        live_vram = await self._read_live_vram(workers)

        assigned_now = 0
        waiting_capacity = 0
        for cam_id, (cam, models) in desired_map.items():
            if cam_id in active_by_camera:
                continue

            req_vram = sum(dm.vram_cost_mb for _, dm in models if dm.requires_gpu)
            chosen = select_fill_first_worker(workers, active_counts, live_vram, req_vram)
            if chosen is None:
                waiting_capacity += 1
                continue

            if chosen.status == WorkerStatus.IDLE:
                await self.provisioner.start_instance(chosen.id, chosen.name)
                chosen.status = WorkerStatus.ONLINE

            new_asg = CameraAssignment(
                camera_id=cam.id,
                worker_id=chosen.id,
                state=AssignmentState.RUNNING,
                reason="fill_first",
            )
            await self.repo.add_assignment(new_asg)
            active_counts[chosen.id] = active_counts.get(chosen.id, 0) + 1
            live_vram[chosen.id] = live_vram.get(chosen.id, 0) + req_vram
            assigned_now += 1

            await self._push_command(
                chosen.id,
                "START_CAMERA",
                {
                    "camera_id": str(cam.id),
                    "stream_path": f"cam_{cam.id}",
                    "zone_config": cam.zone_config,
                    "schedule": cam.schedule,
                    "models": [
                        {"code": dm.code, "config": cm.config} for cm, dm in models
                    ],
                },
            )

        idled_workers = await self._update_idle_workers(workers, active_counts, now)
        await self.repo.commit()

        return ReconcileSummary(
            desired_cameras=len(desired_map),
            assigned_now=assigned_now,
            stopped_now=stopped_now,
            failover_released=failover_released,
            waiting_capacity=waiting_capacity,
            idled_workers=idled_workers,
        )

    async def list_waiting_cameras(
        self, *, now: datetime | None = None
    ) -> list[WaitingCameraRead]:
        now = now or datetime.now(UTC)
        eligible_pairs = await self.repo.list_eligible_cameras_with_models(now)
        active = {a.camera_id for a in await self.repo.list_active_assignments()}
        waiting: list[WaitingCameraRead] = []
        for cam, models in eligible_pairs:
            if not is_within_schedule(cam.schedule, now) or cam.id in active:
                continue
            req_vram = sum(dm.vram_cost_mb for _, dm in models if dm.requires_gpu)
            waiting.append(
                WaitingCameraRead(
                    camera_id=cam.id,
                    camera_name=cam.name,
                    required_vram_mb=req_vram,
                )
            )
        return waiting

    async def _push_command(
        self, worker_id: uuid.UUID, action: str, payload: dict
    ) -> None:
        if self.redis is None:
            return
        await self.redis.xadd(
            f"worker:{worker_id}:cmd",
            {
                "command_id": str(uuid.uuid4()),
                "action": action,
                "payload": json.dumps(payload),
            },
        )

    async def _read_live_vram(self, workers: list) -> dict[uuid.UUID, int]:
        vram_map: dict[uuid.UUID, int] = {}
        if self.redis is None:
            return vram_map
        for w in workers:
            try:
                raw = await self.redis.hgetall(f"worker:{w.id}:hb")
                vram_map[w.id] = int(raw.get("vram_used_mb", 0))
            except Exception:
                vram_map[w.id] = 0
        return vram_map

    async def _consume_acks(self, assignments: list[CameraAssignment]) -> None:
        if self.redis is None:
            return
        try:
            await ensure_consumer_group(self.redis, ACK_STREAM, ACK_GROUP)
            entries = await self.redis.xreadgroup(
                groupname=ACK_GROUP,
                consumername="scheduler-1",
                streams={ACK_STREAM: ">"},
                count=20,
            )
        except Exception:
            return

        if not entries:
            return

        by_cam = {str(a.camera_id): a for a in assignments}
        for _, messages in entries:
            for msg_id, fields in messages:
                cam_id = fields.get("camera_id")
                ok = str(fields.get("ok", "true")).lower() == "true"
                asg = by_cam.get(cam_id or "")
                if asg is not None and not ok:
                    asg.state = AssignmentState.FAILED
                    asg.reason = fields.get("error", "worker_ack_failed")
                    asg.released_at = datetime.now(UTC)
                    assignments.remove(asg)
                await self.redis.xack(ACK_STREAM, ACK_GROUP, msg_id)

    async def _update_idle_workers(
        self, workers: list, active_counts: dict[uuid.UUID, int], now: datetime
    ) -> int:
        grace_sec = get_settings().IDLE_GRACE_SECONDS
        idled = 0
        for worker in workers:
            if worker.status in (WorkerStatus.OFFLINE, WorkerStatus.DRAINING):
                self.idle_tracker.pop(worker.id, None)
                continue

            if active_counts.get(worker.id, 0) > 0:
                self.idle_tracker.pop(worker.id, None)
                continue

            since = self.idle_tracker.setdefault(worker.id, now)
            if (
                worker.status == WorkerStatus.ONLINE
                and (now - since).total_seconds() >= grace_sec
            ):
                worker.status = WorkerStatus.IDLE
                await self.provisioner.stop_instance(worker.id, worker.name)
                idled += 1
        return idled
