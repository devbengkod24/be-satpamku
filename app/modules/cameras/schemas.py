import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.cameras.models import ApprovalStatus, ProposalStatus


class CameraCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    rtsp_url: str = Field(min_length=8, max_length=500)
    schedule: dict = Field(default_factory=dict)
    zone_config: dict = Field(default_factory=dict)


class CameraUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=150)
    rtsp_url: str | None = Field(default=None, min_length=8, max_length=500)
    schedule: dict | None = None
    zone_config: dict | None = None
    desired_on: bool | None = None


class CameraRead(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    rtsp_masked: str
    approval_status: ApprovalStatus
    review_note: str | None
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    desired_on: bool
    schedule: dict
    zone_config: dict
    created_at: datetime


class CameraModelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    camera_id: uuid.UUID
    model_id: uuid.UUID
    config: dict
    price_snapshot: Decimal
    paid_until: datetime | None


class CameraModelsPut(BaseModel):
    model_ids: list[uuid.UUID] = Field(min_length=1)
    configs: dict[uuid.UUID, dict] = Field(default_factory=dict)


class CameraToggleRequest(BaseModel):
    desired_on: bool


class CameraApproveRequest(BaseModel):
    review_note: str | None = None


class CameraRejectRequest(BaseModel):
    review_note: str = Field(min_length=3, max_length=500)


class RtspTestResult(BaseModel):
    reachable: bool
    codec: str | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    snapshot_base64: str | None = None
    error: str | None = None


class ProposalCreate(BaseModel):
    model_id: uuid.UUID
    reason: str | None = None


class ProposalRespond(BaseModel):
    decision: ProposalStatus


class ProposalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    camera_id: uuid.UUID
    model_id: uuid.UUID
    proposed_by: uuid.UUID | None
    status: ProposalStatus
    reason: str | None
    created_at: datetime
    responded_at: datetime | None
