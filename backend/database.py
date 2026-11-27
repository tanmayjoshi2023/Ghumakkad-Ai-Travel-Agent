from collections.abc import Generator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from backend.settings import Settings

DATABASE_CONNECT_TIMEOUT_SECONDS = 5


def create_database_engine(
    settings: Settings,
    database_url: str | None = None,
) -> Engine:
    url_value = database_url or settings.database_url_value
    if not url_value:
        raise RuntimeError("DATABASE_URL is required to use database persistence.")

    url = make_url(url_value)
    backend = url.get_backend_name()
    if backend not in {"postgresql", "sqlite"}:
        raise ValueError("DATABASE_URL must use PostgreSQL or SQLite.")
    if settings.app_env == "production" and backend != "postgresql":
        raise ValueError("Production persistence requires PostgreSQL.")
    if backend == "postgresql":
        if url.drivername == "postgresql":
            url = url.set(drivername="postgresql+psycopg")
        elif url.drivername != "postgresql+psycopg":
            raise ValueError("PostgreSQL DATABASE_URL must use the psycopg driver.")

    engine_kwargs: dict[str, object] = {
        "pool_pre_ping": backend == "postgresql" and settings.db_pool_pre_ping,
        "echo": False,
        "connect_args": (
            {"check_same_thread": False}
            if backend == "sqlite"
            else {"connect_timeout": DATABASE_CONNECT_TIMEOUT_SECONDS}
        ),
    }
    if backend == "postgresql":
        engine_kwargs.update(
            {
                "pool_size": settings.db_pool_size,
                "max_overflow": settings.db_max_overflow,
                "pool_recycle": settings.db_pool_recycle_seconds,
            }
        )
    engine = create_engine(url, **engine_kwargs)
    if backend == "sqlite":

        @event.listens_for(engine, "connect")
        def enable_sqlite_foreign_keys(connection, _record) -> None:
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=15000")
            cursor.close()

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db_session(
    factory: sessionmaker[Session],
) -> Generator[Session, None, None]:
    session = factory()
    try:
        yield session
    finally:
        session.close()
