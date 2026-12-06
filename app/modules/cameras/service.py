import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status

from app.core.config import get_settings
from app.core.security import decrypt_rtsp_url, encrypt_rtsp_url
from app.infra.mediamtx_client import MediaMTXClient
from app.infra.rtsp_probe import mask_rtsp_url, probe_rtsp_stream, validate_rtsp_url
from app.modules.audit.service import AuditLogService
from app.modules.cameras.models import (
    ApprovalStatus,
    Camera,
    CameraModel,
    DetectorProposal,
    ProposalStatus,
)
from app.modules.cameras.repository import CameraRepository
from app.modules.cameras.schemas import (
    CameraCreate,
    CameraRead,
    CameraUpdate,
    ProposalCreate,
    RtspTestResult,
)
from app.modules.detection_models.models import DetectionModel
from app.modules.detection_models.repository import DetectionModelRepository
from app.modules.users.models import User


class CameraService:
    def __init__(
        self,
        repo: CameraRepository,
        model_repo: DetectionModelRepository,
        audit: AuditLogService,
        probe_fn=probe_rtsp_stream,
        mediamtx: MediaMTXClient | None = None,
    ) -> None:
        self.repo = repo
        self.model_repo = model_repo
        self.audit = audit
        self.probe_fn = probe_fn
        self.mediamtx = mediamtx or MediaMTXClient()

    async def create_camera(self, payload: CameraCreate, owner: User) -> CameraRead:
        allow_private = get_settings().ALLOW_PRIVATE_RTSP_TEST
        validate_rtsp_url(payload.rtsp_url, allow_private=allow_private)

        camera = Camera(
            user_id=owner.id,
            name=payload.name.strip(),
            rtsp_url_encrypted=encrypt_rtsp_url(payload.rtsp_url.strip()),
            approval_status=ApprovalStatus.PENDING,
            schedule=payload.schedule,
            zone_config=payload.zone_config,
        )
        await self.repo.create(camera)
        await self.repo.commit()
        await self.repo.refresh(camera)
        return self._to_read(camera)

    async def list_user_cameras(self, owner: User) -> list[CameraRead]:
        cameras = await self.repo.list_by_user(owner.id)
        return [self._to_read(cam) for cam in cameras]

    async def get_user_camera(self, camera_id: uuid.UUID, owner: User) -> CameraRead:
        camera = await self._get_owned_or_404(camera_id, owner.id)
        return self._to_read(camera)

    async def update_camera(
        self, camera_id: uuid.UUID, payload: CameraUpdate, owner: User
    ) -> CameraRead:
        camera = await self._get_owned_or_404(camera_id, owner.id)
        if payload.name is not None:
            camera.name = payload.name.strip()
        if payload.schedule is not None:
            camera.schedule = payload.schedule
        if payload.zone_config is not None:
            camera.zone_config = payload.zone_config
        if payload.desired_on is not None:
            camera.desired_on = payload.desired_on
        if payload.rtsp_url is not None:
            allow_private = get_settings().ALLOW_PRIVATE_RTSP_TEST
            validate_rtsp_url(payload.rtsp_url, allow_private=allow_private)
            camera.rtsp_url_encrypted = encrypt_rtsp_url(payload.rtsp_url.strip())
            camera.approval_status = ApprovalStatus.PENDING
            camera.review_note = None

        await self.repo.commit()
        await self.repo.refresh(camera)
        return self._to_read(camera)

    async def toggle_camera(
        self, camera_id: uuid.UUID, desired_on: bool, owner: User
    ) -> CameraRead:
        camera = await self._get_owned_or_404(camera_id, owner.id)
        camera.desired_on = desired_on
        await self.repo.commit()
        await self.repo.refresh(camera)
        return self._to_read(camera)

    async def delete_camera(self, camera_id: uuid.UUID, owner: User) -> None:
        camera = await self._get_owned_or_404(camera_id, owner.id)
        await self.repo.delete(camera)
        await self.repo.commit()
        await self.mediamtx.remove_path(f"cam_{camera_id}")

    async def get_live_url(self, camera_id: uuid.UUID, owner: User) -> dict:
        camera = await self._get_owned_or_404(camera_id, owner.id)
        if camera.approval_status != ApprovalStatus.APPROVED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Kamera belum disetujui admin.",
            )
        return {
            "camera_id": str(camera.id),
            "webrtc_url": self.mediamtx.build_webrtc_url(f"cam_{camera.id}"),
        }

    async def set_camera_models(
        self,
        camera_id: uuid.UUID,
        model_ids: list[uuid.UUID],
        configs: dict[uuid.UUID, dict],
        owner: User,
    ) -> list[CameraModel]:
        await self._get_owned_or_404(camera_id, owner.id)
        unique_ids = list(dict.fromkeys(model_ids))
        models_by_id: dict[uuid.UUID, DetectionModel] = {}

        for mid in unique_ids:
            model = await self.model_repo.get_by_id(mid)
            if model is None or not model.is_active:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Model {mid} tidak ditemukan atau nonaktif.",
                )
            models_by_id[mid] = model

        selected_set = set(unique_ids)
        for model in models_by_id.values():
            if model.requires_model_id and model.requires_model_id not in selected_set:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Model '{model.code}' wajib dipilih bersama model induknya.",
                )

        existing_items = {
            item.model_id: item for item in await self.repo.list_camera_models(camera_id)
        }
        new_items: list[CameraModel] = []
        for mid in unique_ids:
            model = models_by_id[mid]
            prev = existing_items.get(mid)
            merged_cfg = {**(model.default_config or {}), **configs.get(mid, {})}
            new_items.append(
                CameraModel(
                    camera_id=camera_id,
                    model_id=mid,
                    config=merged_cfg,
                    price_snapshot=prev.price_snapshot if prev else model.price_per_camera_monthly,
                    paid_until=prev.paid_until if prev else None,
                )
            )

        await self.repo.replace_camera_models(camera_id, new_items)
        await self.repo.commit()
        return await self.repo.list_camera_models(camera_id)

    async def list_for_admin(
        self, approval_status: ApprovalStatus | None
    ) -> list[CameraRead]:
        cameras = await self.repo.list_for_admin(approval_status=approval_status)
        return [self._to_read(cam) for cam in cameras]

    async def test_connection(self, camera_id: uuid.UUID) -> RtspTestResult:
        camera = await self._get_or_404(camera_id)
        raw_url = decrypt_rtsp_url(camera.rtsp_url_encrypted)
        allow_private = get_settings().ALLOW_PRIVATE_RTSP_TEST
        validate_rtsp_url(raw_url, allow_private=allow_private)

        probe = await self.probe_fn(raw_url)
        return RtspTestResult(
            reachable=probe.reachable,
            codec=probe.codec,
            width=probe.width,
            height=probe.height,
            fps=probe.fps,
            snapshot_base64=probe.snapshot_base64,
            error=probe.error,
        )

    async def approve_camera(
        self, camera_id: uuid.UUID, review_note: str | None, actor: User
    ) -> CameraRead:
        camera = await self._get_or_404(camera_id)
        camera.approval_status = ApprovalStatus.APPROVED
        camera.review_note = review_note
        camera.reviewed_by = actor.id
        camera.reviewed_at = datetime.now(UTC)

        await self.audit.record(
            actor=actor,
            action="camera.approve",
            target_type="camera",
            target_id=camera.id,
            reason=review_note,
        )
        await self.repo.commit()
        await self.repo.refresh(camera)
        raw_url = decrypt_rtsp_url(camera.rtsp_url_encrypted)
        await self.mediamtx.add_path(f"cam_{camera.id}", raw_url)
        return self._to_read(camera)

    async def reject_camera(
        self, camera_id: uuid.UUID, review_note: str, actor: User
    ) -> CameraRead:
        camera = await self._get_or_404(camera_id)
        camera.approval_status = ApprovalStatus.REJECTED
        camera.review_note = review_note
        camera.reviewed_by = actor.id
        camera.reviewed_at = datetime.now(UTC)

        await self.audit.record(
            actor=actor,
            action="camera.reject",
            target_type="camera",
            target_id=camera.id,
            reason=review_note,
        )
        await self.repo.commit()
        await self.repo.refresh(camera)
        return self._to_read(camera)

    async def create_proposal(
        self, camera_id: uuid.UUID, payload: ProposalCreate, actor: User
    ) -> DetectorProposal:
        await self._get_or_404(camera_id)
        model = await self.model_repo.get_by_id(payload.model_id)
        if model is None or not model.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Model deteksi tidak ditemukan atau nonaktif.",
            )

        proposal = DetectorProposal(
            camera_id=camera_id,
            model_id=payload.model_id,
            proposed_by=actor.id,
            status=ProposalStatus.PENDING,
            reason=payload.reason,
        )
        await self.repo.create_proposal(proposal)
        await self.audit.record(
            actor=actor,
            action="camera.proposal_create",
            target_type="detector_proposal",
            target_id=proposal.id,
            reason=payload.reason,
            diff={"camera_id": str(camera_id), "model_id": str(payload.model_id)},
        )
        await self.repo.commit()
        await self.repo.refresh(proposal)
        return proposal

    async def list_proposals(
        self, camera_id: uuid.UUID, owner: User
    ) -> list[DetectorProposal]:
        await self._get_owned_or_404(camera_id, owner.id)
        return await self.repo.list_proposals_by_camera(camera_id)

    async def respond_proposal(
        self,
        camera_id: uuid.UUID,
        proposal_id: uuid.UUID,
        decision: ProposalStatus,
        owner: User,
    ) -> DetectorProposal:
        if decision == ProposalStatus.PENDING:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Keputusan harus approved atau rejected.",
            )

        await self._get_owned_or_404(camera_id, owner.id)
        proposal = await self.repo.get_proposal_by_id(proposal_id)
        if proposal is None or proposal.camera_id != camera_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Usulan detektor tidak ditemukan.",
            )
        if proposal.status != ProposalStatus.PENDING:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Usulan detektor sudah diproses sebelumnya.",
            )

        proposal.status = decision
        proposal.responded_at = datetime.now(UTC)

        if decision == ProposalStatus.APPROVED:
            model = await self.model_repo.get_by_id(proposal.model_id)
            if model is None or not model.is_active:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Model deteksi tidak lagi aktif.",
                )
            existing = await self.repo.list_camera_models(camera_id)
            existing_ids = {item.model_id for item in existing}
            if model.requires_model_id and model.requires_model_id not in existing_ids:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Model '{model.code}' membutuhkan model induknya aktif di kamera ini.",
                )
            if model.id not in existing_ids:
                await self.repo.add_camera_model(
                    CameraModel(
                        camera_id=camera_id,
                        model_id=model.id,
                        config=dict(model.default_config or {}),
                        price_snapshot=model.price_per_camera_monthly,
                        paid_until=None,
                    )
                )

        await self.repo.commit()
        await self.repo.refresh(proposal)
        return proposal

    async def _get_or_404(self, camera_id: uuid.UUID) -> Camera:
        camera = await self.repo.get_by_id(camera_id)
        if camera is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Kamera tidak ditemukan.",
            )
        return camera

    async def _get_owned_or_404(
        self, camera_id: uuid.UUID, user_id: uuid.UUID
    ) -> Camera:
        camera = await self._get_or_404(camera_id)
        if camera.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda tidak memiliki akses ke kamera ini.",
            )
        return camera

    @staticmethod
    def _to_read(camera: Camera) -> CameraRead:
        masked = mask_rtsp_url(decrypt_rtsp_url(camera.rtsp_url_encrypted))
        return CameraRead(
            id=camera.id,
            user_id=camera.user_id,
            name=camera.name,
            rtsp_masked=masked,
            approval_status=camera.approval_status,
            review_note=camera.review_note,
            reviewed_by=camera.reviewed_by,
            reviewed_at=camera.reviewed_at,
            desired_on=camera.desired_on,
            schedule=camera.schedule,
            zone_config=camera.zone_config,
            created_at=camera.created_at,
        )
