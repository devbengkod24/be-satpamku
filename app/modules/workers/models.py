import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class WorkerStatus(str, enum.Enum):
    ONLINE = "online"
    IDLE = "idle"
    DRAINING = "draining"
    OFFLINE = "offline"


class AssignmentState(str, enum.Enum):
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    FAILED = "failed"
    RELEASED = "released"


class Worker(Base):
    """Registry worker GPU (IdeaPad, Legion, atau cloud GPU)."""

    __tablename__ = "workers"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    gpu_name: Mapped[str] = mapped_column(String(150), nullable=False)
    vram_total_mb: Mapped[int] = mapped_column(Integer, nullable=False)
    max_cameras: Mapped[int] = mapped_column(Integer, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    status: Mapped[WorkerStatus] = mapped_column(
        Enum(WorkerStatus, name="worker_status", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=WorkerStatus.OFFLINE,
    )
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CameraAssignment(Base):
    """Penempatan kamera aktif ke worker; maksimal 1 assignment aktif per kamera."""

    __tablename__ = "camera_assignments"
    __table_args__ = (
        Index(
            "uq_active_camera_assignment",
            "camera_id",
            unique=True,
            postgresql_where=text("state NOT IN ('released', 'failed')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    camera_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True
    )
    worker_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    state: Mapped[AssignmentState] = mapped_column(
        Enum(AssignmentState, name="assignment_state", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=AssignmentState.STARTING,
    )
    reason: Mapped[str | None] = mapped_column(String(150), nullable=True)
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
