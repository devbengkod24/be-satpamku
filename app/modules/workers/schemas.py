import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.workers.models import AssignmentState, WorkerStatus


class WorkerRegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
    gpu_name: str = Field(min_length=2, max_length=150)
    vram_total_mb: int = Field(gt=0)
    max_cameras: int = Field(ge=1, le=64)
    priority: int = Field(default=10, ge=1, le=100)


class WorkerUpdateRequest(BaseModel):
    max_cameras: int | None = Field(default=None, ge=1, le=64)
    priority: int | None = Field(default=None, ge=1, le=100)
    status: WorkerStatus | None = None
    reason: str | None = None


class WorkerHeartbeatLive(BaseModel):
    running_cameras: int = 0
    vram_used_mb: int = 0
    vram_total_mb: int = 0
    cpu_pct: float = 0.0
    status: str = "online"


class WorkerRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    gpu_name: str
    vram_total_mb: int
    max_cameras: int
    priority: int
    status: WorkerStatus
    last_heartbeat_at: datetime | None
    live: WorkerHeartbeatLive | None = None


class CameraAssignmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    camera_id: uuid.UUID
    worker_id: uuid.UUID
    state: AssignmentState
    reason: str | None
    assigned_at: datetime
    released_at: datetime | None
