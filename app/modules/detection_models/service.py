import uuid

from fastapi import HTTPException, status

from app.modules.audit.service import AuditLogService
from app.modules.detection_models.models import DetectionModel
from app.modules.detection_models.repository import DetectionModelRepository
from app.modules.detection_models.schemas import (
    DetectionModelCreate,
    DetectionModelUpdate,
    ThresholdsUpdate,
)
from app.modules.users.models import User


class DetectionModelService:

    def __init__(self, repo: DetectionModelRepository, audit: AuditLogService) -> None:
        self.repo = repo
        self.audit = audit

    async def list_models(self, *, active_only: bool) -> list[DetectionModel]:
        return await self.repo.list_models(active_only=active_only)

    async def create_model(self, payload: DetectionModelCreate, actor: User) -> DetectionModel:
        existing = await self.repo.get_by_code(payload.code)
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Kode model '{payload.code}' sudah terdaftar.",
            )

        if payload.requires_model_id is not None:
            await self._ensure_parent_exists(payload.requires_model_id)

        model = DetectionModel(
            code=payload.code.strip().lower(),
            name=payload.name.strip(),
            description=payload.description,
            requires_gpu=payload.requires_gpu,
            vram_cost_mb=payload.vram_cost_mb,
            price_per_camera_monthly=payload.price_per_camera_monthly,
            default_config=payload.default_config,
            requires_model_id=payload.requires_model_id,
            is_active=payload.is_active,
        )
        await self.repo.create(model)
        await self.audit.record(
            actor=actor,
            action="model.create",
            target_type="detection_model",
            target_id=model.id,
            diff={"code": model.code, "price": str(model.price_per_camera_monthly)},
        )
        return await self.repo.commit_and_refresh(model)

    async def update_model(
        self, model_id: uuid.UUID, payload: DetectionModelUpdate, actor: User
    ) -> DetectionModel:
        model = await self._get_or_404(model_id)

        if payload.requires_model_id is not None:
            if payload.requires_model_id == model.id:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Model tidak boleh bergantung pada dirinya sendiri.",
                )
            await self._ensure_parent_exists(payload.requires_model_id)

        update_data = payload.model_dump(exclude_unset=True, exclude={"reason"})
        diff: dict = {}
        for field, new_val in update_data.items():
            old_val = getattr(model, field)
            if old_val != new_val:
                diff[field] = {"old": str(old_val), "new": str(new_val)}
                setattr(model, field, new_val)

        if diff:
            await self.audit.record(
                actor=actor,
                action="model.update",
                target_type="detection_model",
                target_id=model.id,
                reason=payload.reason,
                diff=diff,
            )
        return await self.repo.commit_and_refresh(model)

    async def update_thresholds(
        self, model_id: uuid.UUID, payload: ThresholdsUpdate, actor: User
    ) -> DetectionModel:
        model = await self._get_or_404(model_id)
        old_config = dict(model.default_config or {})
        model.default_config = payload.default_config

        await self.audit.record(
            actor=actor,
            action="model.thresholds_update",
            target_type="detection_model",
            target_id=model.id,
            reason=payload.reason,
            diff={"old": old_config, "new": payload.default_config},
        )
        return await self.repo.commit_and_refresh(model)

    async def deactivate_model(self, model_id: uuid.UUID, actor: User) -> DetectionModel:
        model = await self._get_or_404(model_id)
        if not model.is_active:
            return model

        model.is_active = False
        await self.audit.record(
            actor=actor,
            action="model.deactivate",
            target_type="detection_model",
            target_id=model.id,
            diff={"is_active": {"old": True, "new": False}},
        )
        return await self.repo.commit_and_refresh(model)

    async def _get_or_404(self, model_id: uuid.UUID) -> DetectionModel:
        model = await self.repo.get_by_id(model_id)
        if model is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Model deteksi tidak ditemukan.",
            )
        return model

    async def _ensure_parent_exists(self, parent_id: uuid.UUID) -> None:
        parent = await self.repo.get_by_id(parent_id)
        if parent is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Model induk (requires_model_id) tidak ditemukan.",
            )
