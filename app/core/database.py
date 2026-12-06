from collections.abc import AsyncGenerator
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base class untuk seluruh model SQLAlchemy."""


def _build_asyncpg_url_and_args(raw_url: str) -> tuple[str, dict]:
    """Menyesuaikan URL PostgreSQL Neon agar kompatibel dengan driver asyncpg maupun psycopg.

    asyncpg tidak menerima query param `sslmode`/`channel_binding`, dan PgBouncer
    pooler Neon membutuhkan `statement_cache_size=0`. Sebaliknya, psycopg3 memakai
    `sslmode` langsung dan menolak argumen `ssl` serta `statement_cache_size`.
    """
    parsed = urlparse(raw_url)
    if "asyncpg" not in parsed.scheme:
        return raw_url, {}

    query = parse_qs(parsed.query)
    connect_args: dict = {}

    if "sslmode" in query:
        ssl_mode = query.pop("sslmode")[0]
        if ssl_mode in ("require", "verify-ca", "verify-full"):
            connect_args["ssl"] = "require"

    query.pop("channel_binding", None)

    if "-pooler" in (parsed.hostname or ""):
        connect_args["statement_cache_size"] = 0

    clean_query = urlencode(query, doseq=True)
    clean_url = urlunparse(parsed._replace(query=clean_query))
    return clean_url, connect_args


settings = get_settings()
_async_url, _connect_args = _build_asyncpg_url_and_args(settings.DATABASE_URL)

engine = create_async_engine(
    _async_url,
    echo=settings.DEBUG,
    pool_pre_ping=True,
    connect_args=_connect_args,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency FastAPI untuk menyediakan async DB session per request."""
    async with AsyncSessionLocal() as session:
        yield session
