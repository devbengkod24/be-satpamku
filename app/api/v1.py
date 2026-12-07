from fastapi import APIRouter

from app.modules.admin_stats.router import router as admin_stats_router
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.billing.router import router as billing_router
from app.modules.cameras.router import router as cameras_router
from app.modules.detection_models.router import router as detection_models_router
from app.modules.events.router import router as events_router
from app.modules.scheduler.router import router as scheduler_router
from app.modules.workers.router import router as workers_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(auth_router)
api_v1_router.include_router(detection_models_router)
api_v1_router.include_router(cameras_router)
api_v1_router.include_router(billing_router)
api_v1_router.include_router(admin_stats_router)
api_v1_router.include_router(events_router)
api_v1_router.include_router(workers_router)
api_v1_router.include_router(scheduler_router)
api_v1_router.include_router(audit_router)
