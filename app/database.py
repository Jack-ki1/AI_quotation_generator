"""SQLAlchemy 2.0 engine + session — sync by default, async-ready."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


def _build_engine():
    settings = get_settings()
    url = settings.database_url
    # SQLite needs check_same_thread=False for FastAPI's threaded sync routes
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    # Future flag is implicit in 2.0, keep echo tied to DEBUG
    return create_engine(url, connect_args=connect_args, pool_pre_ping=True, echo=settings.debug)


engine = _build_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    """FastAPI dependency yielding a session that is always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables. Safe to call on every startup."""
    # Import models to register them on Base.metadata
    from . import models  # noqa: F401

    Base.metadata.create_all(bind=engine)


# ------------------------------------------------------------------
# Optional async engine (used when DATABASE_URL uses async driver like
# sqlite+aiosqlite or postgresql+asyncpg). Not required for tests.
# ------------------------------------------------------------------
try:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    _settings = get_settings()
    _async_url = _settings.database_url
    # Map sync sqlite URL to async variant automatically
    if _async_url.startswith("sqlite:///") and "+aiosqlite" not in _async_url:
        _async_url = _async_url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)

    _async_engine = None
    _AsyncSessionLocal = None
    if "+aiosqlite" in _async_url or "+asyncpg" in _async_url:
        _async_engine = create_async_engine(_async_url, pool_pre_ping=True)
        _AsyncSessionLocal = async_sessionmaker(
            _async_engine, expire_on_commit=False, class_=AsyncSession
        )

    async def get_async_db():
        if _AsyncSessionLocal is None:
            raise RuntimeError("Async DB not configured for this DATABASE_URL")
        async with _AsyncSessionLocal() as session:
            yield session

    async def init_async_db() -> None:
        if _async_engine is None:
            return
        from . import models  # noqa: F401

        async with _async_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

except ImportError:
    pass
