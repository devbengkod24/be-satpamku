import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AlarmLabel(str, enum.Enum):
    TRUE_ALARM = "true_alarm"
    FALSE_ALARM = "false_alarm"


class Event(Base):
    """Rekaman alarm anomali dari AI Worker beserta feedback user & validasi resmi annotator."""

    __tablename__ = "events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    camera_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True
    )
    trigger_source: Mapped[str] = mapped_column(String(64), nullable=False)
    predicted_class: Mapped[str] = mapped_column(String(100), nullable=False)
    peak_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    suspect_track_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    meta: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    clip_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    snapshot_key: Mapped[str | None] = mapped_column(String(255), nullable=True)

    user_feedback: Mapped[AlarmLabel | None] = mapped_column(
        Enum(AlarmLabel, name="alarm_label", values_callable=lambda e: [m.value for m in e]),
        nullable=True,
    )
    verified_label: Mapped[AlarmLabel | None] = mapped_column(
        Enum(AlarmLabel, name="alarm_label", values_callable=lambda e: [m.value for m in e]),
        nullable=True,
    )
    true_class: Mapped[str | None] = mapped_column(String(100), nullable=True)
    true_suspect_track_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
