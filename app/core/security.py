from datetime import UTC, datetime, timedelta

import jwt
from cryptography.fernet import Fernet
from pwdlib import PasswordHash

from app.core.config import get_settings

_password_hash = PasswordHash.recommended()


def hash_password(plain_password: str) -> str:
    """Menghasilkan hash password menggunakan Argon2."""
    return _password_hash.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Memverifikasi password plain terhadap hash tersimpan."""
    return _password_hash.verify(plain_password, password_hash)


def create_access_token(subject: str, role: str) -> str:
    """Membuat JWT access token berumur pendek."""
    settings = get_settings()
    expire = datetime.now(UTC) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": subject, "role": role, "type": "access", "exp": expire}
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(subject: str) -> str:
    """Membuat JWT refresh token."""
    settings = get_settings()
    expire = datetime.now(UTC) + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload = {"sub": subject, "type": "refresh", "exp": expire}
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    """Mendekode dan memvalidasi JWT token."""
    settings = get_settings()
    return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])


def _get_fernet() -> Fernet:
    key = get_settings().RTSP_ENCRYPTION_KEY
    if not key:
        raise RuntimeError("RTSP_ENCRYPTION_KEY belum diatur di environment.")
    return Fernet(key.encode("utf-8"))


def encrypt_rtsp_url(rtsp_url: str) -> bytes:
    """Mengenkripsi URL RTSP sebelum disimpan ke kolom bytea database."""
    return _get_fernet().encrypt(rtsp_url.encode("utf-8"))


def decrypt_rtsp_url(encrypted_url: bytes) -> str:
    """Mendekripsi URL RTSP dari database untuk kebutuhan internal/worker."""
    return _get_fernet().decrypt(encrypted_url).decode("utf-8")
