import os
from pathlib import Path
from sqlite3 import Connection

from sqlalchemy import URL, create_engine, event, make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    pass


default_path = Path(__file__).resolve().parents[1] / "rapid_aid.sqlite3"
database_path = Path(os.getenv("RAPID_AID_DB_PATH", str(default_path))).expanduser().resolve()


def build_engine():
    raw = os.getenv("DATABASE_URL", "").strip()
    if not raw:
        if os.getenv("RENDER") or "DATABASE_URL" in os.environ:
            raise RuntimeError("DATABASE_URL is required for hosted deployments.")
        return create_engine(URL.create("sqlite", database=str(database_path)), hide_parameters=True)
    url = make_url(raw)
    if url.drivername not in {"postgres", "postgresql", "postgresql+psycopg"}:
        raise RuntimeError("Use a PostgreSQL DATABASE_URL.")
    if url.host not in {"localhost", "127.0.0.1", "::1"}:
        if url.query.get("sslmode") not in {"require", "verify-ca", "verify-full"}:
            url = url.update_query_dict({"sslmode": "require"})
    return create_engine(url.set(drivername="postgresql+psycopg"), hide_parameters=True,
                         pool_pre_ping=True, pool_size=3, max_overflow=2,
                         connect_args={"prepare_threshold": None, "connect_timeout": 15})


engine = build_engine()


def enable_foreign_keys(connection: Connection, _connection_record: object) -> None:
    cursor = connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys = ON")
    finally:
        cursor.close()


if engine.dialect.name == "sqlite":
    event.listen(engine, "connect", enable_foreign_keys)


def duplicate_email(exc: IntegrityError) -> bool:
    diag = getattr(exc.orig, "diag", None)
    return (str(exc.orig) == "UNIQUE constraint failed: users.email"
            or getattr(diag, "constraint_name", None) in {"users_email_key", "users_email_lower"})


SessionLocal = sessionmaker(bind=engine)
