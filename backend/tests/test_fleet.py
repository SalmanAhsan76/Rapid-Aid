from collections import Counter
from time import time
from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select, update
from db_support import isolated_engine
from sqlalchemy.orm import sessionmaker

from app import fleet, init_db
from app.accounts import token_digest
from app.models import AccountSession, Dispatch, EmergencyReport, EmergencyUnit, User


class FleetTests(TestCase):
    def setUp(self):
        self.engine = isolated_engine(self, "sqlite://")
        with patch.object(init_db, "engine", self.engine):
            init_db.main()
        self.sessions = sessionmaker(bind=self.engine)
        self.enterContext(patch.object(fleet, "SessionLocal", self.sessions))
        with self.sessions.begin() as session:
            for role in ("admin", "operator", "public"):
                user = User(name=role, email=f"{role}@example.test", role=role, password_hash="unused")
                session.add(user)
                session.flush()
                session.add(AccountSession(user_id=user.id, token_hash=token_digest(role), expires_at=int(time()) + 600))
        self.payload = dict(name=" DEMO-1 ", unit_type="rescue", latitude=33.654, longitude=73.001)

    def test_seed_upgrade_preserves_edits_and_does_not_recreate_renamed_units(self):
        if self.engine.dialect.name == "postgresql":
            with self.engine.begin() as connection:
                connection.execute(update(EmergencyUnit).where(EmergencyUnit.name == "AMB-01").values(name="Clinic"))
            with patch.object(init_db, "engine", self.engine):
                init_db.main()
            with self.sessions() as session:
                names = session.scalars(select(EmergencyUnit.name)).all()
                self.assertEqual(len(names), 12)
                self.assertIn("Clinic", names)
                self.assertNotIn("AMB-01", names)
            return
        with self.engine.begin() as connection:
            # Reproduce the four-unit database created by step 8.
            connection.exec_driver_sql("DELETE FROM emergency_units WHERE name NOT LIKE '%-01'")
            connection.exec_driver_sql("PRAGMA user_version = 0")
            connection.execute(update(EmergencyUnit).where(EmergencyUnit.name == "AMB-01").values(speed_kmh=29))
            init_db.upgrade(connection)
            connection.execute(update(EmergencyUnit).where(EmergencyUnit.name == "AMB-01").values(name="Clinic"))
            init_db.upgrade(connection)
        units = fleet.list_units("operator")
        self.assertEqual(Counter(u.unit_type for u in units), {"ambulance": 4, "fire_truck": 3, "rescue": 3, "police": 2})
        self.assertEqual(next(u.speed_kmh for u in units if u.name == "Clinic"), 29)

    def test_admin_edits_visible_to_operator_and_inactive_state_is_consistent(self):
        unit = fleet.create_unit(fleet.UnitCreate(**self.payload), "admin")
        self.assertEqual(unit.name, "DEMO-1")
        moved = fleet.patch_unit(unit.id, fleet.UnitPatch(latitude=33.660, longitude=72.988, active=False), "admin")
        self.assertEqual((moved.active, moved.status), (False, "unavailable"))
        self.assertIn(moved, fleet.list_units("operator"))
        with self.assertRaises(HTTPException) as conflict:
            fleet.patch_unit(unit.id, fleet.UnitPatch(status="available"), "admin")
        self.assertEqual(conflict.exception.status_code, 409)
        restored = fleet.patch_unit(unit.id, fleet.UnitPatch(active=True, status="available"), "admin")
        self.assertEqual((restored.latitude, restored.longitude, restored.status), (33.660, 72.988, "available"))

    def test_dispatched_unit_cannot_be_freed_by_fleet_editor(self):
        with self.sessions.begin() as session:
            report = EmergencyReport(owner_id=session.scalar(select(User.id).where(User.role == "public")),
                                     category="medical", severity="low", description="Simulation", affected_people=1,
                                     immediate_danger=False, latitude=33.65, longitude=73)
            session.add(report)
            session.flush()
            dispatch = Dispatch(report_id=report.id, unit_id=1, status="arrived")
            session.add(dispatch)
        self.assertEqual(fleet.list_units("operator")[0].status, "assigned")
        with self.assertRaises(HTTPException) as busy:
            fleet.patch_unit(1, fleet.UnitPatch(status="available"), "admin")
        self.assertEqual(busy.exception.status_code, 409)
        with self.sessions.begin() as session:
            session.execute(update(Dispatch).values(status="completed"))
        self.assertEqual(fleet.patch_unit(1, fleet.UnitPatch(status="unavailable"), "admin").status, "unavailable")

    def test_roles_conflicts_and_invalid_fields(self):
        data = fleet.UnitCreate(**self.payload)
        for token, expected in [(None, 401), ("public", 403), ("operator", 403)]:
            for action in (lambda: fleet.create_unit(data, token), lambda: fleet.patch_unit(1, fleet.UnitPatch(name="X"), token)):
                with self.assertRaises(HTTPException) as denied:
                    action()
                self.assertEqual(denied.exception.status_code, expected)
        created = fleet.create_unit(data, "admin")
        with self.assertRaises(HTTPException) as duplicate:
            fleet.create_unit(data, "admin")
        self.assertEqual(duplicate.exception.status_code, 409)
        for patch_data in ({}, {"name": None}):
            with self.assertRaises(HTTPException) as invalid:
                fleet.patch_unit(created.id, fleet.UnitPatch(**patch_data), "admin")
            self.assertEqual(invalid.exception.status_code, 422)
        for invalid in ({"latitude": 0}, {"speed_kmh": 0}, {"unit_type": "truck"}, {"status": "assigned"}, {"name": "  "}):
            with self.assertRaises(ValidationError):
                fleet.UnitCreate(**(self.payload | invalid))
        self.assertEqual(fleet.unit_requirements("operator")["accident"], ("ambulance", "police"))
