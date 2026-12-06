import asyncio
import logging
from datetime import UTC, datetime

from app.core.database import AsyncSessionLocal
from app.infra.redis_client import get_redis
from app.modules.workers.models import WorkerStatus
from app.modules.workers.repository import WorkerRepository
from app.modules.workers.service import parse_heartbeat_hash

logger = logging.getLogger(__name__)


async def sync_worker_heartbeats_once(repo: WorkerRepository, redis) -> None:
    workers = await repo.list_workers()
    if not workers:
        return

    now = datetime.now(UTC)
    changed = False

    for worker in workers:
        raw = await redis.hgetall(f"worker:{worker.id}:hb")
        hb = parse_heartbeat_hash(raw)
        if hb is None:
            if worker.status != WorkerStatus.OFFLINE:
                worker.status = WorkerStatus.OFFLINE
                changed = True
            continue

        worker.last_heartbeat_at = now
        if worker.status != WorkerStatus.DRAINING:
            target_status = (
                WorkerStatus.IDLE if hb.status == WorkerStatus.IDLE.value else WorkerStatus.ONLINE
            )
            if worker.status != target_status:
                worker.status = target_status
        changed = True

    if changed:
        await repo.commit()


async def run_heartbeat_sync(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            redis = get_redis()
            async with AsyncSessionLocal() as session:
                await sync_worker_heartbeats_once(WorkerRepository(session), redis)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Heartbeat sync retry in 5s: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=5.0)
        except TimeoutError:
            continue
