import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class DetectionModelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    description: str | None
    requires_gpu: bool
    vram_cost_mb: int
    price_per_camera_monthly: Decimal
    default_config: dict
    requires_model_id: uuid.UUID | None
    is_active: bool


class DetectionModelCreate(BaseModel):
    code: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=2, max_length=150)
    description: str | None = None
    requires_gpu: bool = True
    vram_cost_mb: int = Field(default=0, ge=0)
    price_per_camera_monthly: Decimal = Field(ge=Decimal("0.00"))
    default_config: dict = Field(default_factory=dict)
    requires_model_id: uuid.UUID | None = None
    is_active: bool = True


class DetectionModelUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    description: str | None = None
    requires_gpu: bool | None = None
    vram_cost_mb: int | None = Field(default=None, ge=0)
    price_per_camera_monthly: Decimal | None = Field(default=None, ge=Decimal("0.00"))
    requires_model_id: uuid.UUID | None = None
    is_active: bool | None = None
    reason: str | None = None


class ThresholdsUpdate(BaseModel):
    default_config: dict
    reason: str | None = None
