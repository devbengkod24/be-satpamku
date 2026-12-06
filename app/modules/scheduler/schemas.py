import uuid

from pydantic import BaseModel


class ReconcileSummary(BaseModel):
    desired_cameras: int
    assigned_now: int
    stopped_now: int
    failover_released: int
    waiting_capacity: int
    idled_workers: int


class WaitingCameraRead(BaseModel):
    camera_id: uuid.UUID
    camera_name: str
    required_vram_mb: int
