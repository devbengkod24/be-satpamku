import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.cameras.models import ApprovalStatus, Camera, CameraModel
from app.modules.detection_models.models import DetectionModel
from app.modules.workers.models import AssignmentState, CameraAssignment, Worker


class SchedulerRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_workers(self) -> list[Worker]:
        res = await self.db.execute(
            select(Worker).order_by(Worker.priority.asc(), Worker.name.asc())
        )
        return list(res.scalars().all())

    async def list_active_assignments(self) -> list[CameraAssignment]:
        res = await self.db.execute(
            select(CameraAssignment).where(
                CameraAssignment.state.not_in(
                    [AssignmentState.RELEASED, AssignmentState.FAILED]
                )
            )
        )
        return list(res.scalars().all())

    async def list_eligible_cameras_with_models(
        self, now: datetime
    ) -> list[tuple[Camera, list[tuple[CameraModel, DetectionModel]]]]:
        cam_res = await self.db.execute(
            select(Camera).where(
                Camera.approval_status == ApprovalStatus.APPROVED,
                Camera.desired_on.is_(True),
            )
        )
        cameras = list(cam_res.scalars().all())
        if not cameras:
            return []

        cm_res = await self.db.execute(
            select(CameraModel, DetectionModel)
            .join(DetectionModel, CameraModel.model_id == DetectionModel.id)
            .where(
                CameraModel.camera_id.in_([c.id for c in cameras]),
                CameraModel.paid_until.is_not(None),
                CameraModel.paid_until > now,
                DetectionModel.is_active.is_(True),
            )
        )
        grouped: dict[uuid.UUID, list[tuple[CameraModel, DetectionModel]]] = {}
        for cm, dm in cm_res.all():
            grouped.setdefault(cm.camera_id, []).append((cm, dm))

        return [(cam, grouped[cam.id]) for cam in cameras if cam.id in grouped]

    async def add_assignment(self, assignment: CameraAssignment) -> CameraAssignment:
        self.db.add(assignment)
        await self.db.flush()
        return assignment

    async def commit(self) -> None:
        await self.db.commit()
