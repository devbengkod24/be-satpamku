import uuid
from datetime import UTC, datetime

from fastapi import Depends
from fastapi.testclient import TestClient

from app.core.deps import get_current_user, require_roles
from app.core.security import create_access_token
from app.main import app
from app.modules.auth.router import _get_auth_service
from app.modules.auth.service import AuthService
from app.modules.users.models import User, UserRole


class FakeUserRepo:

    def __init__(self) -> None:
        self.by_id: dict[uuid.UUID, User] = {}
        self.by_email: dict[str, User] = {}

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return self.by_id.get(user_id)

    async def get_by_email(self, email: str) -> User | None:
        return self.by_email.get(email.strip().lower())

    async def create(
        self,
        *,
        email: str,
        password_hash: str,
        full_name: str,
        role: UserRole = UserRole.USER,
    ) -> User:
        user = User(
            id=uuid.uuid4(),
            email=email.strip().lower(),
            password_hash=password_hash,
            full_name=full_name.strip(),
            role=role,
            billing_anchor_day=1,
            is_active=True,
            created_at=datetime.now(UTC),
        )
        self.by_id[user.id] = user
        self.by_email[user.email] = user
        return user


def test_register_login_refresh_and_me() -> None:
    fake_repo = FakeUserRepo()
    app.dependency_overrides[_get_auth_service] = lambda: AuthService(fake_repo)  # type: ignore[arg-type]

    async def _fake_current_user() -> User:
        return next(iter(fake_repo.by_id.values()))

    app.dependency_overrides[get_current_user] = _fake_current_user

    try:
        client = TestClient(app)

        # 1. Register user baru (role selalu user)
        res = client.post(
            "/auth/register",
            json={"email": "Budi@Example.com", "password": "Password123!", "full_name": "Budi"},
        )
        assert res.status_code == 201
        body = res.json()
        assert body["email"] == "budi@example.com"
        assert body["role"] == "user"

        # 2. Register duplikat ditolak (409)
        dup = client.post(
            "/auth/register",
            json={"email": "budi@example.com", "password": "Password123!", "full_name": "Budi"},
        )
        assert dup.status_code == 409

        # 3. Login salah password ditolak (401)
        bad_login = client.post(
            "/auth/login",
            json={"email": "budi@example.com", "password": "SalahPassword"},
        )
        assert bad_login.status_code == 401

        # 4. Login sukses
        login_res = client.post(
            "/auth/login",
            json={"email": "budi@example.com", "password": "Password123!"},
        )
        assert login_res.status_code == 200
        tokens = login_res.json()
        assert tokens["token_type"] == "bearer"
        assert tokens["access_token"]
        assert tokens["refresh_token"]

        # 5. Refresh dengan access_token harus ditolak (401)
        bad_refresh = client.post(
            "/auth/refresh",
            json={"refresh_token": tokens["access_token"]},
        )
        assert bad_refresh.status_code == 401

        # 6. Refresh dengan refresh_token sukses
        refresh_res = client.post(
            "/auth/refresh",
            json={"refresh_token": tokens["refresh_token"]},
        )
        assert refresh_res.status_code == 200
        assert refresh_res.json()["access_token"]

        # 7. /auth/me mengembalikan profil user
        me_res = client.get("/auth/me")
        assert me_res.status_code == 200
        assert me_res.json()["email"] == "budi@example.com"
    finally:
        app.dependency_overrides.clear()


def test_rbac_4_roles_guard() -> None:
    @app.get("/_test/admin-only")
    async def _admin_only(
        user: User = Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.ADMIN_OPS)),
    ) -> dict:
        return {"role": user.role.value}

    @app.get("/_test/annotator-only")
    async def _annotator_only(
        user: User = Depends(require_roles(UserRole.ANNOTATOR, UserRole.SUPER_ADMIN)),
    ) -> dict:
        return {"role": user.role.value}

    active_role = {"role": UserRole.USER}

    async def _mock_user() -> User:
        return User(
            id=uuid.uuid4(),
            email="tester@satpamku.id",
            password_hash="x",
            full_name="Tester",
            role=active_role["role"],
            billing_anchor_day=1,
            is_active=True,
            created_at=datetime.now(UTC),
        )

    app.dependency_overrides[get_current_user] = _mock_user
    try:
        client = TestClient(app)

        # User biasa ditolak di admin & annotator
        active_role["role"] = UserRole.USER
        assert client.get("/_test/admin-only").status_code == 403
        assert client.get("/_test/annotator-only").status_code == 403

        # Annotator ditolak di admin-only, diizinkan di annotator-only
        active_role["role"] = UserRole.ANNOTATOR
        assert client.get("/_test/admin-only").status_code == 403
        assert client.get("/_test/annotator-only").status_code == 200

        # Admin Ops diizinkan di admin-only, ditolak di annotator-only
        active_role["role"] = UserRole.ADMIN_OPS
        assert client.get("/_test/admin-only").status_code == 200
        assert client.get("/_test/annotator-only").status_code == 403

        # Super Admin diizinkan di keduanya
        active_role["role"] = UserRole.SUPER_ADMIN
        assert client.get("/_test/admin-only").status_code == 200
        assert client.get("/_test/annotator-only").status_code == 200

        # Pastikan create_access_token menghasilkan string token valid
        token = create_access_token(str(uuid.uuid4()), UserRole.SUPER_ADMIN.value)
        assert isinstance(token, str) and len(token) > 20
    finally:
        app.dependency_overrides.clear()
        app.router.routes = [
            r for r in app.router.routes if getattr(r, "path", "") not in {"/_test/admin-only", "/_test/annotator-only"}
        ]
