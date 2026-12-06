from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Konfigurasi utama aplikasi yang dimuat dari environment / file .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Satpamku Control Plane"
    APP_ENV: str = "development"
    DEBUG: bool = True

    DATABASE_URL: str = "postgresql+asyncpg://satpamku:satpamku_dev@localhost:5432/satpamku"
    DIRECT_DATABASE_URL: str = "postgresql+psycopg://satpamku:satpamku_dev@localhost:5432/satpamku"

    JWT_SECRET_KEY: str = "dev-only-change-in-env"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    RTSP_ENCRYPTION_KEY: str = ""

    REDIS_URL: str = "redis://localhost:6379/0"

    MINIO_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_BUCKET: str = "satpamku-events"
    MINIO_SECURE: bool = False

    MEDIAMTX_API_URL: str = "http://localhost:9997"
    MEDIAMTX_RTSP_URL: str = "rtsp://localhost:8554"
    MEDIAMTX_WEBRTC_URL: str = "http://localhost:8889"

    PAYMENT_PROVIDER: str = "mock"
    IDLE_GRACE_SECONDS: int = 120
    ALLOW_PRIVATE_RTSP_TEST: bool = True


@lru_cache
def get_settings() -> Settings:
    """Mengembalikan singleton Settings agar .env hanya dibaca sekali."""
    return Settings()
