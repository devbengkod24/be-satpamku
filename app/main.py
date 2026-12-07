import asyncio
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import api_v1_router
from app.core.config import get_settings
from app.core.database import get_db
from app.core.logging_config import setup_logging
from app.infra.redis_client import close_redis
from app.modules.events.consumer import run_alarm_consumer
from app.modules.scheduler.runner import run_scheduler_loop
from app.modules.workers.heartbeat import run_heartbeat_sync

settings = get_settings()
setup_logging(debug=settings.DEBUG)


@asynccontextmanager
async def lifespan(_: FastAPI):
    stop_event = asyncio.Event()
    consumer_task = asyncio.create_task(run_alarm_consumer(stop_event))
    hb_task = asyncio.create_task(run_heartbeat_sync(stop_event))
    sched_task = asyncio.create_task(run_scheduler_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        consumer_task.cancel()
        hb_task.cancel()
        sched_task.cancel()
        await asyncio.gather(consumer_task, hb_task, sched_task, return_exceptions=True)
        await close_redis()


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    debug=settings.DEBUG,
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api_v1_router)


@app.get("/health", tags=["system"])
async def health_check(db: AsyncSession = Depends(get_db)) -> dict:
    await db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "env": settings.APP_ENV,
        "database": "connected",
    }
