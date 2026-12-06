"""Impor terpusat seluruh model ORM agar terdeteksi oleh Alembic autogenerate."""

from app.core.database import Base
from app.modules.audit.models import AuditLog
from app.modules.billing.models import Invoice, InvoiceItem, Payment
from app.modules.cameras.models import Camera, CameraModel, DetectorProposal
from app.modules.detection_models.models import DetectionModel
from app.modules.events.models import Event
from app.modules.users.models import User
from app.modules.workers.models import CameraAssignment, Worker

__all__ = [
    "AuditLog",
    "Base",
    "Camera",
    "CameraAssignment",
    "CameraModel",
    "DetectionModel",
    "DetectorProposal",
    "Event",
    "Invoice",
    "InvoiceItem",
    "Payment",
    "User",
    "Worker",
]
