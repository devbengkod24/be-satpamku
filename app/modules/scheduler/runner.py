import asyncio
import logging
import uuid
from datetime import datetime

from app.core.database import AsyncSessionLocal
from app.infra.provisioner import NoopLocalProvisioner
from app.infra.redis_client import get_redis
from app.modules.scheduler.repository import SchedulerRepository
from app.modules.scheduler.service import SchedulerService

logger = logging.getLogger(__name__)

_shared_idle_tracker: dict[uuid.UUID, datetime] = {}
_shared_provisioner = NoopLocalProvisioner()
_LEADER_KEY = "scheduler:leader"


async def run_scheduler_loop(stop_event: asyncio.Event) -> None:
    instance_id = str(uuid.uuid4())
    while not stop_event.is_set():
        try:
            redis = get_redis()
            acquired = await redis.set(_LEADER_KEY, instance_id, nx=True, ex=10)
            current = await redis.get(_LEADER_KEY)
            if acquired or current == instance_id:
                await redis.expire(_LEADER_KEY, 10)
                async with AsyncSessionLocal() as session:
                    service = SchedulerService(
                        SchedulerRepository(session),
                        redis=redis,
                        provisioner=_shared_provisioner,
                        idle_tracker=_shared_idle_tracker,
                    )
                    await service.reconcile_once()
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Scheduler loop retry in 3s: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=3.0)
        except TimeoutError:
            continue
