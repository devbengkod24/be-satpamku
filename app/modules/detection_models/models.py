import uuid
from decimal import Decimal

from sqlalchemy import Boolean, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class DetectionModel(Base):
    """Katalog fitur deteksi AI beserta harga, kebutuhan VRAM, dan threshold default."""

    __tablename__ = "detection_models"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    requires_gpu: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    vram_cost_mb: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    price_per_camera_monthly: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    default_config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    requires_model_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("detection_models.id", ondelete="SET NULL"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
