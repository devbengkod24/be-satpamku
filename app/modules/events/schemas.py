import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.events.models import AlarmLabel


class EventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    camera_id: uuid.UUID
    trigger_source: str
    predicted_class: str
    peak_score: float
    suspect_track_id: int | None
    meta: dict
    clip_url: str | None = None
    snapshot_url: str | None = None
    user_feedback: AlarmLabel | None
    verified_label: AlarmLabel | None
    true_class: str | None
    true_suspect_track_id: int | None
    verified_by: uuid.UUID | None
    verified_at: datetime | None
    occurred_at: datetime


class UserFeedbackRequest(BaseModel):
    feedback: AlarmLabel


class AnnotatorVerifyRequest(BaseModel):
    verified_label: AlarmLabel
    true_class: str | None = None
    true_suspect_track_id: int | None = None
    reason: str | None = None


class BulkVerifyRequest(BaseModel):
    event_ids: list[uuid.UUID] = Field(min_length=1)
    verified_label: AlarmLabel
    true_class: str | None = None
    reason: str | None = None
