"""Copy a current SQLite snapshot into a fresh PostgreSQL database, excluding sessions."""
import argparse
from pathlib import Path
import sqlite3

from sqlalchemy import create_engine, inspect, select

from .database import Base, engine
from .models import AccountSession, User


def transfer(path: Path, target) -> None:
    if target.dialect.name != "postgresql":
        raise ValueError("Set DATABASE_URL to a fresh PostgreSQL database.")
    source = create_engine("sqlite://", creator=lambda: sqlite3.connect(
        path.resolve().as_uri() + "?mode=ro", uri=True), hide_parameters=True)
    try:
        with source.connect() as old, target.begin() as new:
            old.exec_driver_sql("BEGIN")
            new.exec_driver_sql("SELECT pg_advisory_xact_lock(723184602)")
            tables = Base.metadata.sorted_tables
            if set(inspect(new).get_table_names()).intersection(t.name for t in tables):
                raise ValueError("Destination already contains Rapid Aid tables. Use a fresh database.")
            if old.exec_driver_sql("PRAGMA foreign_key_check").first():
                raise ValueError("Source contains broken references.")
            Base.metadata.create_all(new)
            for table in tables:
                if table is AccountSession.__table__:
                    continue
                # Use explicit columns so a legacy source with missing fields fails atomically.
                for batch in old.execute(select(table)).mappings().partitions(50):
                    rows = [dict(row) for row in batch]
                    if table is User.__table__:
                        for row in rows:
                            row["email"] = row["email"].lower()
                    new.execute(table.insert(), rows)
                if "id" in table.c:
                    # Table names are fixed application metadata, never user input.
                    new.exec_driver_sql(
                        f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                        f"COALESCE(MAX(id), 0) + 1, false) FROM {table.name}"
                    )
    finally:
        source.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    transfer(parser.parse_args().snapshot, engine)
    print("Transfer committed. Sign in again on the new site.")
