from time import time
from unittest import TestCase
from unittest.mock import patch

from fastapi import HTTPException
from db_support import isolated_engine
from sqlalchemy.orm import sessionmaker

from app import fleet, reports
from app.accounts import password_hasher, token_digest
from app.database import Base
from app.map_area import EAST, NORTH, SOUTH, WEST
from app.models import AccountSession, User


class ReportHistoryTests(TestCase):
    def setUp(self):
        engine = isolated_engine(self, "sqlite://")
        Base.metadata.create_all(engine)
        sessions = sessionmaker(bind=engine)
        self.enterContext(patch.object(reports, "SessionLocal", sessions))
        self.enterContext(patch.object(fleet, "SessionLocal", sessions))
        with sessions.begin() as session:
            for name, role in (("owner", "public"), ("other", "public"), ("operator", "operator"), ("admin", "admin")):
                user = User(name=name, email=f"{name}@example.test", role=role, password_hash="unused")
                session.add(user)
                session.flush()
                session.add(AccountSession(token_hash=token_digest(name), user_id=user.id, expires_at=int(time()) + 600))

    def submit(self, token, severity="low"):
        data = reports.ReportInput(category="medical", severity=severity, description="Simulation",
                                   affected_people=1, immediate_danger=False, latitude=33.65, longitude=73)
        return reports.submit_report(data, token)["id"]

    def test_owner_visibility_and_operator_queue(self):
        other_id = self.submit("other", "high")
        own_id = self.submit("owner")
        self.assertEqual([r.id for r in reports.report_history(token="owner")["items"]], [own_id])
        self.assertEqual([r.id for r in reports.report_history(token="operator")["items"]], [other_id, own_id])
        self.assertEqual(reports.history_detail(other_id, "operator").id, other_id)
        reports.respond(own_id, reports.ReportUpdate(status="under_review", note="Review started"), "operator")
        self.assertEqual(reports.history_detail(own_id, "owner").status, "under_review")
        for report_id in (other_id, 999):
            with self.assertRaises(HTTPException) as caught:
                reports.history_detail(report_id, "owner")
            self.assertEqual((caught.exception.status_code, caught.exception.detail), (404, "Report not found."))

    def test_admin_can_remove_public_account_and_preserve_reports(self):
        owner_id = next(row.id for row in reports.list_users(token="admin")["items"] if row.name == "owner")
        report_id = self.submit("owner")
        for token in (None, "owner", "operator"):
            with self.assertRaises(HTTPException):
                reports.remove_user(owner_id, token)
        reports.remove_user(owner_id, "admin")
        self.assertEqual([row.name for row in reports.list_users(token="admin")["items"]], ["other"])
        self.assertEqual(reports.overview(token="admin")["users"], 1)
        self.assertEqual(reports.report_details(report_id, "operator")["reporter"].name, "owner")
        with self.assertRaises(HTTPException):
            reports.report_history(token="owner")
        with reports.SessionLocal.begin() as db:
            self.assertIsNone(db.get(AccountSession, token_digest("owner")))
            db.add(User(name="New account", email="owner@example.test", password_hash="unused"))

    def test_only_admin_can_manage_operators(self):
        registration = reports.OperatorRegistration(name="New Operator", email="new@example.test", password="initial-password")
        for token in (None, "owner", "operator"):
            with self.assertRaises(HTTPException):
                reports.create_operator(registration, token)
            with self.assertRaises(HTTPException):
                reports.list_operators(token=token)
        created = reports.create_operator(registration, "admin")
        self.assertEqual(created.email, registration.email)
        with self.assertRaises(HTTPException) as duplicate:
            reports.create_operator(registration, "admin")
        self.assertEqual(duplicate.exception.status_code, 409)
        with reports.SessionLocal.begin() as db:
            user = db.get(User, created.id)
            self.assertEqual(user.role, "operator")
            self.assertTrue(password_hasher.verify(user.password_hash, registration.password))
            db.add(AccountSession(token_hash=token_digest("new"), user_id=created.id, expires_at=int(time()) + 600))
        reset = reports.OperatorPassword(password="replacement-password")
        with self.assertRaises(HTTPException):
            reports.reset_operator_password(created.id, reset, "operator")
        reports.reset_operator_password(created.id, reset, "admin")
        with reports.SessionLocal.begin() as db:
            self.assertTrue(password_hasher.verify(db.get(User, created.id).password_hash, reset.password))
            self.assertIsNone(db.get(AccountSession, token_digest("new")))
        with self.assertRaises(HTTPException):
            reports.remove_operator(created.id, "owner")
        original_operator = next(row for row in reports.list_operators(token="admin")["items"] if row.name == "operator")
        report_id = self.submit("owner")
        reports.respond(report_id, reports.ReportUpdate(status="under_review", note="Reviewed"), "operator")
        reports.remove_operator(original_operator.id, "admin")
        self.assertEqual(reports.report_details(report_id, "admin")["responses"][0]["author"], "operator")
        self.assertEqual([row.id for row in reports.list_operators(token="admin")["items"]], [created.id])
        with self.assertRaises(HTTPException) as denied:
            reports.remove_operator(1, "admin")
        self.assertEqual(denied.exception.status_code, 404)

    def test_map_boundary_and_saved_operator_coordinates(self):
        for latitude, longitude in [(SOUTH, WEST), (NORTH, EAST), (33.649721, 72.99914)]:
            data = reports.ReportInput(category="medical", severity="low", description="Map test",
                                       affected_people=1, immediate_danger=False, latitude=latitude, longitude=longitude)
            report_id = reports.submit_report(data, "owner")["id"]
            entry = reports.list_reports(token="operator")["items"][0]
            self.assertEqual((entry.id, entry.latitude, entry.longitude), (report_id, latitude, longitude))
        for latitude, longitude in [(SOUTH - .001, WEST), (NORTH + .001, EAST),
                                    (SOUTH, WEST - .001), (NORTH, EAST + .001), (73, 33.65)]:
            outside = data.model_copy(update={"latitude": latitude, "longitude": longitude})
            with self.assertRaises(HTTPException) as caught:
                reports.submit_report(outside, "owner")
            self.assertEqual(caught.exception.status_code, 422)
            self.assertIn("demo area", caught.exception.detail)
        self.assertEqual(len(reports.list_reports(token="operator")["items"]), 3)

    def test_unit_map_permissions(self):
        for token, status in [(None, 401), ("owner", 403)]:
            with self.assertRaises(HTTPException) as caught:
                fleet.list_units(token)
            self.assertEqual(caught.exception.status_code, status)
        self.assertEqual(fleet.list_units("operator"), [])
        self.assertEqual(fleet.list_units("admin"), [])

    def test_pagination(self):
        ids = [self.submit("owner") for _ in range(21)]
        first = reports.report_history(token="owner")
        self.assertTrue(first["more"])
        self.assertEqual([r.id for r in first["items"]], ids[:0:-1])
        second = reports.report_history(20, "owner")
        self.assertFalse(second["more"])
        self.assertEqual([r.id for r in second["items"]], ids[:1])

    def test_access_requires_public_or_operator_session(self):
        for token, status in ((None, 401), ("admin", 403)):
            for endpoint in (lambda: reports.report_history(token=token), lambda: reports.history_detail(1, token)):
                with self.assertRaises(HTTPException) as caught:
                    endpoint()
                self.assertEqual(caught.exception.status_code, status)
