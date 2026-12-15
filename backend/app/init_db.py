"""Initialize PostgreSQL or upgrade an existing local SQLite database."""

from sqlalchemy import Table, inspect, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.engine import Connection

from .ai.priority_engine import assess_priority
from .database import Base, database_path, engine
from .models import EmergencyReport, EmergencyUnit, ReportResponse, User


def rebuild_table(connection: Connection, table: Table) -> None:
    previous = f"{table.name}_previous"
    old_columns = {row.name for row in connection.exec_driver_sql(f"PRAGMA table_info({table.name})")}
    columns = ", ".join(column.name for column in table.columns if column.name in old_columns)
    connection.exec_driver_sql(f"ALTER TABLE {table.name} RENAME TO {previous}")
    for index in table.indexes:
        connection.exec_driver_sql(f"DROP INDEX IF EXISTS {index.name}")
    table.create(connection)
    connection.exec_driver_sql(f"INSERT INTO {table.name} ({columns}) SELECT {columns} FROM {previous}")
    connection.exec_driver_sql(f"DROP TABLE {previous}")


def upgrade(connection: Connection) -> None:
    user_schema = connection.exec_driver_sql(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'users'"
    ).scalar_one_or_none()
    if user_schema and "'facility'" not in user_schema:
        rebuild_table(connection, User.__table__)
    reports = EmergencyReport.__table__
    responses = ReportResponse.__table__
    schema = connection.exec_driver_sql(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'emergency_reports'"
    ).scalar_one_or_none()

    if schema and "'wild_animal'" not in schema:
        rebuild_table(connection, reports)
    elif schema and not any(
        row.name == "priority_rule_id" for row in connection.exec_driver_sql("PRAGMA table_info(emergency_reports)")
    ):
        connection.exec_driver_sql("ALTER TABLE emergency_reports ADD COLUMN priority_rule_id VARCHAR(40)")

    response_keys = connection.exec_driver_sql("PRAGMA foreign_key_list(report_responses)")
    if any(row.table == "emergency_reports_previous" for row in response_keys):
        rebuild_table(connection, responses)

    Base.metadata.create_all(connection)
    if "registration_details" not in {row.name for row in connection.exec_driver_sql("PRAGMA table_info(facilities)")}:
        connection.exec_driver_sql("ALTER TABLE facilities ADD COLUMN registration_details JSON")

    if "date_of_birth" not in {row.name for row in connection.exec_driver_sql("PRAGMA table_info(user_profiles)")}:
        connection.exec_driver_sql("ALTER TABLE user_profiles ADD COLUMN date_of_birth DATE")

    seed_and_assess(connection, connection.exec_driver_sql("PRAGMA user_version").scalar_one() < 1)


def seed_and_assess(connection: Connection, seed: bool) -> None:
    reports = EmergencyReport.__table__
    if seed:
        dialect_insert = pg_insert if connection.dialect.name == "postgresql" else insert
        connection.execute(dialect_insert(EmergencyUnit).on_conflict_do_nothing(index_elements=["name"]), [
            {"name": "AMB-01", "unit_type": "ambulance", "latitude": 33.653, "longitude": 72.998},
            {"name": "FIRE-01", "unit_type": "fire_truck", "latitude": 33.646, "longitude": 73.010},
            {"name": "RES-01", "unit_type": "rescue", "latitude": 33.640, "longitude": 72.987},
            {"name": "POL-01", "unit_type": "police", "latitude": 33.660, "longitude": 73.014},
            {"name": "AMB-02", "unit_type": "ambulance", "latitude": 33.641, "longitude": 73.019},
            {"name": "AMB-03", "unit_type": "ambulance", "latitude": 33.662, "longitude": 72.979},
            {"name": "AMB-04", "unit_type": "ambulance", "latitude": 33.633, "longitude": 72.997},
            {"name": "FIRE-02", "unit_type": "fire_truck", "latitude": 33.668, "longitude": 73.021},
            {"name": "FIRE-03", "unit_type": "fire_truck", "latitude": 33.636, "longitude": 72.978},
            {"name": "RES-02", "unit_type": "rescue", "latitude": 33.657, "longitude": 73.026},
            {"name": "RES-03", "unit_type": "rescue", "latitude": 33.649, "longitude": 72.977},
            {"name": "POL-02", "unit_type": "police", "latitude": 33.634, "longitude": 73.009},
        ])
        if connection.dialect.name == "sqlite":
            connection.exec_driver_sql("PRAGMA user_version = 1")

    unassessed = connection.execute(
        select(
            reports.c.id, reports.c.severity, reports.c.affected_people, reports.c.immediate_danger,
            reports.c.priority, reports.c.priority_reason,
        ).where(or_(reports.c.priority.is_(None), reports.c.priority_rule_id.is_(None)))
    ).all()
    for report in unassessed:
        decision = assess_priority(report.severity, report.affected_people, report.immediate_danger)
        if report.priority is None or report.priority == decision.priority:
            values = {
                "priority": decision.priority, "priority_reason": decision.reason, "priority_rule_id": decision.rule_id,
            }
        else:
            values = {
                "priority_reason": report.priority_reason or "Priority retained from the earlier report.",
                "priority_rule_id": "LEGACY_PRIORITY",
            }
        connection.execute(reports.update().where(reports.c.id == report.id).values(**values))


def main() -> None:
    if engine.dialect.name == "postgresql":
        with engine.begin() as connection:
            # Serialize concurrent cold starts, including overlapping Render deployments.
            connection.exec_driver_sql("SELECT pg_advisory_xact_lock(723184602)")
            seed = not inspect(connection).has_table(EmergencyUnit.__tablename__)
            Base.metadata.create_all(connection)
            seed_and_assess(connection, seed)
        print("PostgreSQL initialized.")
        return
    with engine.connect() as connection:
        # Keep child references pointed at the permanent table name during a rebuild.
        connection.exec_driver_sql("PRAGMA foreign_keys = OFF")
        connection.exec_driver_sql("PRAGMA legacy_alter_table = ON")
        try:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            upgrade(connection)
            broken = connection.exec_driver_sql("PRAGMA foreign_key_check").first()
            if broken is not None:
                raise RuntimeError(f"SQLite upgrade found a broken foreign key in {broken.table}, row {broken.rowid}.")
            connection.commit()
        finally:
            connection.rollback()
            connection.exec_driver_sql("PRAGMA legacy_alter_table = OFF")
            connection.exec_driver_sql("PRAGMA foreign_keys = ON")
    print(f"SQLite initialized at {database_path}")


if __name__ == "__main__":
    main()
