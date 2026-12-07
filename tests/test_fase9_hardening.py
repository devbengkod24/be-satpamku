import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.deps import get_current_user
from app.core.rate_limit import RateLimiter
from app.infra.mediamtx_client import MediaMTXClient
from app.main import app
from app.modules.audit.service import AuditLogService
from app.modules.cameras.models import ApprovalStatus, Camera
from app.modules.cameras.router import _get_service as _get_camera_service
from app.modules.cameras.service import CameraService
from app.modules.users.models import User, UserRole


def test_rate_limiter_blocks_after_max_requests() -> None:
    limiter = RateLimiter(max_requests=3, window_seconds=60)
    key = f"test:{uuid.uuid4()}"

    async def _run() -> None:
        await limiter.check(key)
        await limiter.check(key)
        await limiter.check(key)
        with pytest.raises(HTTPException) as exc:
            await limiter.check(key)
        assert exc.value.status_code == 429

    asyncio.run(_run())


def test_camera_live_url_and_mediamtx_paths(monkeypatch) -> None:
    fernet_key = Fernet.generate_key().decode()
    monkeypatch.setattr(get_settings(), "RTSP_ENCRYPTION_KEY", fernet_key)

    owner = User(
        id=uuid.uuid4(),
        email="owner@satpamku.id",
        password_hash="x",
        full_name="Owner",
        role=UserRole.USER,
        billing_anchor_day=1,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    other = User(
        id=uuid.uuid4(),
        email="other@satpamku.id",
        password_hash="x",
        full_name="Other",
        role=UserRole.USER,
        billing_anchor_day=1,
        is_active=True,
        created_at=datetime.now(UTC),
    )
    cam = Camera(
        id=uuid.uuid4(),
        user_id=owner.id,
        name="Lobi",
        rtsp_url_encrypted=b"x",
        approval_status=ApprovalStatus.APPROVED,
        desired_on=True,
        schedule={},
        zone_config={},
        created_at=datetime.now(UTC),
    )

    class _Repo:
        async def get_by_id(self, cid: uuid.UUID) -> Camera | None:
            return cam if cid == cam.id else None

    service = CameraService(
        _Repo(),  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        AuditLogService(None),  # type: ignore[arg-type]
        mediamtx=MediaMTXClient(),
    )

    current = {"user": owner}
    app.dependency_overrides[get_current_user] = lambda: current["user"]
    app.dependency_overrides[_get_camera_service] = lambda: service

    try:
        client = TestClient(app)
        res = client.get(f"/api/v1/cameras/{cam.id}/live-url")
        assert res.status_code == 200
        assert res.json()["webrtc_url"].endswith(f"/cam_{cam.id}/whep")

        current["user"] = other
        assert client.get(f"/api/v1/cameras/{cam.id}/live-url").status_code == 403
    finally:
        app.dependency_overrides.clear()
