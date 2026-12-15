import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from sqlalchemy import create_engine, select
from db_support import isolated_engine
from app.database import Base
from app.import_sqlite import transfer
from app.models import AccountSession, ProfilePhoto, User


@skipUnless(os.getenv("RAPID_AID_TEST_POSTGRES"), "requires local PostgreSQL")
class TransferTests(TestCase):
    def test_fresh_database_only(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "sample.sqlite3"
        source = create_engine("sqlite:///" + str(path))
        self.addCleanup(source.dispose)
        Base.metadata.create_all(source)
        with source.begin() as db:
            db.execute(User.__table__.insert().values(id=12, name="Test", email="Example@demo.test",
                                                      password_hash="unused"))
            db.execute(ProfilePhoto.__table__.insert().values(user_id=12, jpeg=b"sample"))
            db.execute(AccountSession.__table__.insert().values(user_id=12, token_hash="unused", expires_at=1))
        target = isolated_engine(self, "sqlite://")
        transfer(path, target)
        with self.assertRaises(ValueError):
            transfer(path, target)
        with target.begin() as db:
            self.assertIsNone(db.scalar(select(AccountSession.token_hash)))
            self.assertEqual(db.scalar(select(ProfilePhoto.jpeg)), b"sample")
            self.assertEqual(db.scalar(select(User.email)), "example@demo.test")
            result = db.execute(User.__table__.insert().values(name="New", email="new@demo.test",
                                                                password_hash="unused"))
            self.assertEqual(result.inserted_primary_key[0], 13)
