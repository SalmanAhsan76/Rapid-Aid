from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from sqlalchemy import create_engine, event
from sqlalchemy.schema import CreateTable

from app import init_db
from app.models import EmergencyReport, ReportResponse, User


class DatabaseUpgradeTests(TestCase):
    def test_preserves_responses_when_rebuilding_legacy_reports(self) -> None:
        self.check_upgrade(legacy_reports=True, broken_response_key=False)

    def test_repairs_previously_retargeted_response_key(self) -> None:
        self.check_upgrade(legacy_reports=False, broken_response_key=True)

    def check_upgrade(self, *, legacy_reports: bool, broken_response_key: bool) -> None:
        with self.subTest(legacy_reports=legacy_reports):
            directory = self.enterContext(TemporaryDirectory())
            database = Path(directory) / "test.sqlite3"
            engine = create_engine(f"sqlite:///{database}")

            @event.listens_for(engine, "connect")
            def foreign_keys_on(connection, _record):
                connection.execute("PRAGMA foreign_keys = ON")

            self.addCleanup(engine.dispose)
            report_sql = str(CreateTable(EmergencyReport.__table__).compile(engine))
            report_sql = report_sql.replace("\n\tpriority_rule_id VARCHAR(40),", "")
            if legacy_reports:
                report_sql = report_sql.replace(", 'flood', 'wild_animal'", "")
            response_sql = str(CreateTable(ReportResponse.__table__).compile(engine))
            if broken_response_key:
                response_sql = response_sql.replace("REFERENCES emergency_reports (", "REFERENCES emergency_reports_previous (")

            with closing(sqlite3.connect(database)) as fixture:
                fixture.execute(str(CreateTable(User.__table__).compile(engine)))
                fixture.execute(report_sql)
                fixture.execute("CREATE INDEX ix_emergency_reports_owner_id ON emergency_reports(owner_id)")
                fixture.execute(response_sql)
                fixture.execute("CREATE INDEX ix_report_responses_report_id ON report_responses(report_id)")
                fixture.execute("INSERT INTO users (id, name, email, password_hash) VALUES (1, 'Demo', 'demo@example.test', 'fixture')")
                fixture.executemany(
                    """INSERT INTO emergency_reports
                    (id, owner_id, category, severity, description, affected_people, immediate_danger,
                    latitude, longitude, priority, priority_reason)
                    VALUES (?, 1, 'medical', 'high', 'Demo', 3, 0, 31, 74, ?, ?)""",
                    [(1, "critical", None), (2, "low", "Earlier review"), (3, None, None)],
                )
                fixture.execute("INSERT INTO report_responses (report_id, admin_id, status, note) VALUES (1, 1, 'pending', 'Earlier response')")
                fixture.commit()

            with patch.object(init_db, "engine", engine), patch.object(init_db, "database_path", database):
                init_db.main()
                init_db.main()

            with engine.begin() as connection:
                self.assertEqual(connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one(), 1)
                self.assertEqual(connection.exec_driver_sql("PRAGMA foreign_key_check").all(), [])
                self.assertEqual(
                    connection.exec_driver_sql("SELECT note FROM report_responses").all(),
                    [("Earlier response",)],
                )
                connection.exec_driver_sql(
                    "INSERT INTO report_responses (report_id, admin_id, status, note) VALUES (1, 1, 'under_review', 'New response')"
                )
                priorities = connection.exec_driver_sql(
                    "SELECT priority, priority_rule_id, priority_reason FROM emergency_reports ORDER BY id"
                ).all()
                self.assertEqual(priorities[0][:2], ("critical", "RULE_MULTI_HIGH"))
                self.assertEqual(priorities[1], ("low", "LEGACY_PRIORITY", "Earlier review"))
                self.assertEqual(priorities[2][:2], ("critical", "RULE_MULTI_HIGH"))
