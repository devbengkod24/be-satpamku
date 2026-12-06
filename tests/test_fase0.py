from app.core.database import _build_asyncpg_url_and_args
from app.db_models import Base


def test_neon_pooler_url_conversion() -> None:
    raw = (
        "postgresql+asyncpg://user:pass@ep-cool-pooler.ap-southeast-1.aws.neon.tech"
        "/neondb?sslmode=require&channel_binding=require"
    )
    clean_url, connect_args = _build_asyncpg_url_and_args(raw)
    assert "sslmode" not in clean_url
    assert "channel_binding" not in clean_url
    assert connect_args["ssl"] == "require"
    assert connect_args["statement_cache_size"] == 0


def test_all_12_tables_registered() -> None:
    expected_tables = {
        "users",
        "detection_models",
        "cameras",
        "camera_models",
        "detector_proposals",
        "invoices",
        "invoice_items",
        "payments",
        "workers",
        "camera_assignments",
        "events",
        "audit_logs",
    }
    assert expected_tables.issubset(set(Base.metadata.tables.keys()))
