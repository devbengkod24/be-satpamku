import csv
import io
import json
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException, status

from app.modules.audit.service import AuditLogService
from app.modules.events.models import AlarmLabel, Event
from app.modules.events.repository import EventRepository
from app.modules.events.schemas import (
    AnnotatorVerifyRequest,
    BulkVerifyRequest,
    EventRead,
)
from app.modules.events.ws_manager import alarm_ws_manager
from app.modules.users.models import User


class EventService:
    def __init__(
        self,
        repo: EventRepository,
        audit: AuditLogService,
        storage,
        ws_manager=alarm_ws_manager,
    ) -> None:
        self.repo = repo
        self.audit = audit
        self.storage = storage
        self.ws_manager = ws_manager

    async def ingest_alarm_payload(self, raw: dict) -> EventRead | None:
        try:
            camera_id = uuid.UUID(str(raw["camera_id"]))
        except (KeyError, ValueError):
            return None

        owner_id = await self.repo.get_camera_owner_id(camera_id)
        if owner_id is None:
            return None

        meta = raw.get("meta") or {}
        if isinstance(meta, str):
            meta = json.loads(meta)

        occurred_raw = raw.get("occurred_at")
        occurred_at = (
            datetime.fromisoformat(occurred_raw)
            if isinstance(occurred_raw, str)
            else datetime.now(UTC)
        )

        event = Event(
            camera_id=camera_id,
            trigger_source=str(raw.get("trigger_source", "unknown")),
            predicted_class=str(raw.get("predicted_class", "unknown")),
            peak_score=float(raw.get("peak_score", 0.0)),
            suspect_track_id=(
                int(raw["suspect_track_id"])
                if raw.get("suspect_track_id") not in (None, "", "null")
                else None
            ),
            meta=meta,
            clip_key=raw.get("clip_key"),
            snapshot_key=raw.get("snapshot_key"),
            occurred_at=occurred_at,
        )
        await self.repo.create(event)
        await self.repo.commit()
        await self.repo.refresh(event)

        event_read = self._to_read(event)
        await self.ws_manager.broadcast_alarm(
            owner_id,
            {
                "type": "alarm",
                "event": event_read.model_dump(mode="json"),
            },
        )
        return event_read

    async def list_user_events(
        self, user: User, *, limit: int = 50, offset: int = 0
    ) -> list[EventRead]:
        events = await self.repo.list_by_user(user.id, limit=limit, offset=offset)
        return [self._to_read(e) for e in events]

    async def get_user_event(self, event_id: uuid.UUID, user: User) -> EventRead:
        event = await self._get_or_404(event_id)
        owner_id = await self.repo.get_camera_owner_id(event.camera_id)
        if owner_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda tidak memiliki akses ke event ini.",
            )
        return self._to_read(event)

    async def submit_user_feedback(
        self, event_id: uuid.UUID, feedback: AlarmLabel, user: User
    ) -> EventRead:
        event = await self._get_or_404(event_id)
        owner_id = await self.repo.get_camera_owner_id(event.camera_id)
        if owner_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda tidak memiliki akses ke event ini.",
            )

        event.user_feedback = feedback
        await self.repo.commit()
        await self.repo.refresh(event)
        return self._to_read(event)

    async def list_admin_events(
        self, *, unverified_only: bool = False, limit: int = 50, offset: int = 0
    ) -> list[EventRead]:
        events = await self.repo.list_for_admin(
            unverified_only=unverified_only, limit=limit, offset=offset
        )
        return [self._to_read(e) for e in events]

    async def verify_event(
        self, event_id: uuid.UUID, payload: AnnotatorVerifyRequest, actor: User
    ) -> EventRead:
        event = await self._get_or_404(event_id)
        event.verified_label = payload.verified_label
        event.true_class = payload.true_class
        event.true_suspect_track_id = payload.true_suspect_track_id
        event.verified_by = actor.id
        event.verified_at = datetime.now(UTC)

        await self.audit.record(
            actor=actor,
            action="event.verify",
            target_type="event",
            target_id=event.id,
            reason=payload.reason,
            diff={
                "verified_label": payload.verified_label.value,
                "true_class": payload.true_class,
                "true_suspect_track_id": payload.true_suspect_track_id,
            },
        )
        await self.repo.commit()
        await self.repo.refresh(event)
        return self._to_read(event)

    async def bulk_verify(
        self, payload: BulkVerifyRequest, actor: User
    ) -> list[EventRead]:
        events = await self.repo.list_by_ids(payload.event_ids)
        if not events:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Event tidak ditemukan.",
            )

        now = datetime.now(UTC)
        for ev in events:
            ev.verified_label = payload.verified_label
            if payload.true_class is not None:
                ev.true_class = payload.true_class
            ev.verified_by = actor.id
            ev.verified_at = now

        await self.audit.record(
            actor=actor,
            action="event.bulk_verify",
            target_type="event",
            reason=payload.reason,
            diff={
                "count": len(events),
                "verified_label": payload.verified_label.value,
            },
        )
        await self.repo.commit()
        return [self._to_read(ev) for ev in events]

    async def export_labels_csv(self) -> str:
        events = await self.repo.list_verified_for_export()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "event_id",
                "camera_id",
                "trigger_source",
                "predicted_class",
                "verified_label",
                "true_class",
                "suspect_track_id",
                "true_suspect_track_id",
                "clip_key",
                "snapshot_key",
                "occurred_at",
            ]
        )
        for ev in events:
            writer.writerow(
                [
                    str(ev.id),
                    str(ev.camera_id),
                    ev.trigger_source,
                    ev.predicted_class,
                    ev.verified_label.value if ev.verified_label else "",
                    ev.true_class or "",
                    ev.suspect_track_id if ev.suspect_track_id is not None else "",
                    (
                        ev.true_suspect_track_id
                        if ev.true_suspect_track_id is not None
                        else ""
                    ),
                    ev.clip_key or "",
                    ev.snapshot_key or "",
                    ev.occurred_at.isoformat(),
                ]
            )
        return buf.getvalue()

    async def _get_or_404(self, event_id: uuid.UUID) -> Event:
        event = await self.repo.get_by_id(event_id)
        if event is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Event tidak ditemukan.",
            )
        return event

    def _to_read(self, event: Event) -> EventRead:
        clip_url = None
        snap_url = None
        if self.storage is not None:
            try:
                clip_url = self.storage.get_presigned_url(event.clip_key)
                snap_url = self.storage.get_presigned_url(event.snapshot_key)
            except Exception:
                clip_url = None
                snap_url = None

        return EventRead(
            id=event.id,
            camera_id=event.camera_id,
            trigger_source=event.trigger_source,
            predicted_class=event.predicted_class,
            peak_score=event.peak_score,
            suspect_track_id=event.suspect_track_id,
            meta=event.meta,
            clip_url=clip_url,
            snapshot_url=snap_url,
            user_feedback=event.user_feedback,
            verified_label=event.verified_label,
            true_class=event.true_class,
            true_suspect_track_id=event.true_suspect_track_id,
            verified_by=event.verified_by,
            verified_at=event.verified_at,
            occurred_at=event.occurred_at,
        )
