import asyncio
import logging

from app.core.database import AsyncSessionLocal
from app.infra.minio_client import MinioStorageClient
from app.infra.redis_client import ensure_consumer_group, get_redis
from app.modules.audit.repository import AuditLogRepository
from app.modules.audit.service import AuditLogService
from app.modules.events.repository import EventRepository
from app.modules.events.service import EventService

logger = logging.getLogger(__name__)

ALARM_STREAM = "events:alarms"
ALARM_GROUP = "be"
CONSUMER_NAME = "be-main-1"


async def run_alarm_consumer(stop_event: asyncio.Event) -> None:
    storage = MinioStorageClient()
    while not stop_event.is_set():
        try:
            redis = get_redis()
            await ensure_consumer_group(redis, ALARM_STREAM, ALARM_GROUP)
            entries = await redis.xreadgroup(
                groupname=ALARM_GROUP,
                consumername=CONSUMER_NAME,
                streams={ALARM_STREAM: ">"},
                count=10,
                block=2000,
            )
            if not entries:
                continue

            for _, messages in entries:
                for msg_id, fields in messages:
                    async with AsyncSessionLocal() as session:
                        service = EventService(
                            EventRepository(session),
                            AuditLogService(AuditLogRepository(session)),
                            storage,
                        )
                        await service.ingest_alarm_payload(fields)
                    await redis.xack(ALARM_STREAM, ALARM_GROUP, msg_id)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Alarm consumer retry in 3s: %s", exc)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=3.0)
            except TimeoutError:
                continue
