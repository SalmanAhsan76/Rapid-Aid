"""Optional local PostgreSQL run. Never use the application's DATABASE_URL for tests."""
import os
from uuid import uuid4

from sqlalchemy import create_engine, make_url
from sqlalchemy.schema import CreateSchema, DropSchema


def isolated_engine(case, sqlite_url):
    raw = os.getenv("RAPID_AID_TEST_POSTGRES")
    if not raw:
        engine = create_engine(sqlite_url)
    else:
        url = make_url(raw)
        if url.host not in ("127.0.0.1", "localhost") or url.drivername != "postgresql+psycopg":
            raise ValueError("Tests require a local postgresql+psycopg URL")
        schema = "test_" + uuid4().hex
        engine = create_engine(url, connect_args={"options": f"-c search_path={schema}"})
        with engine.begin() as connection:
            connection.execute(CreateSchema(schema))

        def cleanup():
            with engine.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))

        case.addCleanup(engine.dispose)
        case.addCleanup(cleanup)
        return engine
    case.addCleanup(engine.dispose)
    return engine
