import asyncio
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.logging_config import setup_logging
from app.infra.redis_client import close_redis
from app.modules.admin_stats.router import router as admin_stats_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.billing.router import router as billing_router
from app.modules.cameras.router import router as cameras_router
from app.modules.detection_models.router import router as detection_models_router
from app.modules.events.consumer import run_alarm_consumer
from app.modules.events.router import router as events_router
from app.modules.scheduler.router import router as scheduler_router
from app.modules.scheduler.runner import run_scheduler_loop
from app.modules.workers.heartbeat import run_heartbeat_sync
from app.modules.workers.router import router as workers_router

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
    version="0.1.0",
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
app.include_router(auth_router)
app.include_router(detection_models_router)
app.include_router(cameras_router)
app.include_router(billing_router)
app.include_router(admin_stats_router)
app.include_router(events_router)
app.include_router(workers_router)
app.include_router(scheduler_router)
app.include_router(audit_router)


@app.get("/health", tags=["system"])
async def health_check(db: AsyncSession = Depends(get_db)) -> dict:
    await db.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "service": settings.APP_NAME,
        "env": settings.APP_ENV,
        "database": "connected",
    }
