from contextlib import closing
from pathlib import Path
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import unittest

from app.backup import snapshot, restore


@unittest.skipUnless(shutil.which("openssl"), "OpenSSL required")
class BackupTests(unittest.TestCase):
    def test_online_backup_and_safe_restore(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        source, folder, keys = root / "demo.db", root / "archive", root / "keys"
        snapshot(source, folder, keys, "upgrade")
        self.assertFalse(source.exists())
        with closing(sqlite3.connect(source)) as db:
            db.execute("CREATE TABLE demo(value)")
            db.execute("INSERT INTO demo VALUES (42)")
            db.commit()
            snapshot(source, folder, keys, "daily")
            snapshot(source, folder, keys, "upgrade")
        key = keys / "recovery.pem"
        archive = next(folder.glob("daily-*.cms"))
        target = root / "restored.db"
        restore(archive, key, target)
        with closing(sqlite3.connect(target)) as db:
            self.assertEqual(db.execute("SELECT value FROM demo").fetchone(), (42,))
        with self.assertRaises(FileExistsError):
            restore(archive, key, source)
        data = bytearray(archive.read_bytes())
        data[-1] ^= 1
        archive.write_bytes(data)
        with self.assertRaises(subprocess.CalledProcessError):
            restore(archive, key, root / "broken.db")
        self.assertFalse((root / "broken.db").exists())
        key.unlink()
        with self.assertRaises(RuntimeError):
            snapshot(source, folder, keys, "upgrade")
