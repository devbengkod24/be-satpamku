from datetime import timedelta

from minio import Minio
from minio.commonconfig import ENABLED, Filter
from minio.lifecycleconfig import Expiration, LifecycleConfig, Rule

from app.core.config import get_settings


class MinioStorageClient:
    def __init__(self) -> None:
        settings = get_settings()
        self.bucket = settings.MINIO_BUCKET
        self.client = Minio(
            settings.MINIO_ENDPOINT,
            access_key=settings.MINIO_ACCESS_KEY,
            secret_key=settings.MINIO_SECRET_KEY,
            secure=settings.MINIO_SECURE,
        )

    def ensure_bucket(self, *, retention_days: int = 30) -> None:
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)
        self.ensure_retention_policy(days=retention_days)

    def ensure_retention_policy(self, *, days: int = 30) -> None:
        config = LifecycleConfig(
            [
                Rule(
                    ENABLED,
                    rule_filter=Filter(prefix="events/"),
                    rule_id="satpamku-events-retention",
                    expiration=Expiration(days=days),
                )
            ]
        )
        self.client.set_bucket_lifecycle(self.bucket, config)

    def get_presigned_url(
        self, object_key: str | None, *, expires_minutes: int = 15
    ) -> str | None:
        if not object_key:
            return None
        return self.client.presigned_get_object(
            self.bucket,
            object_key,
            expires=timedelta(minutes=expires_minutes),
        )

    def put_bytes(self, object_key: str, data: bytes, content_type: str) -> None:
        import io

        self.ensure_bucket()
        self.client.put_object(
            self.bucket,
            object_key,
            data=io.BytesIO(data),
            length=len(data),
            content_type=content_type,
        )
