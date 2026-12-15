"""Encrypted online SQLite backups for the Compose deployment."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
import time


def openssl(*args):
    subprocess.run(["openssl", *map(str, args)], check=True)


def validate(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("SQLite integrity check failed")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
            raise RuntimeError("Empty database")


def restore(archive, key, target):
    target = target.absolute()
    if target.exists():
        raise FileExistsError(target)
    with TemporaryDirectory(dir=target.parent) as work:
        plain = Path(work) / "restore.sqlite3"
        openssl("cms", "-decrypt", "-binary", "-inform", "DER", "-in", archive,
                "-inkey", key, "-out", plain)
        validate(plain)
        if os.name == "nt":
            plain.rename(target)  # Windows refuses to replace an existing file.
        else:
            os.link(plain, target)


def snapshot(source, folder, keys, kind):
    folder.mkdir(exist_ok=True)
    keys.mkdir(exist_ok=True)
    key = keys / "recovery.pem"
    cert = keys / "recipient.pem"
    if not key.exists():
        if cert.exists() or any(folder.glob("*.cms")):
            raise RuntimeError("Missing backup key. Restore the original key volume.")
        with TemporaryDirectory(dir=keys) as work:
            temp = Path(work) / "key"
            openssl("genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072", "-out", temp)
            temp.chmod(0o600)
            temp.replace(key)
    if not cert.exists():
        openssl("req", "-new", "-x509", "-key", key, "-days", "3650",
                "-subj", "/CN=Rapid Aid backup", "-out", cert)
    if not source.exists() and kind == "upgrade" and not any(folder.glob("*.cms")):
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target = folder / f"{kind}-{stamp}.cms"
    with TemporaryDirectory() as work:
        plain = Path(work) / "snapshot.sqlite3"
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            with closing(sqlite3.connect(plain)) as dest:
                db.backup(dest)
        with TemporaryDirectory(dir=folder) as staging:
            encrypted = Path(staging) / "backup.cms"
            openssl("cms", "-encrypt", "-binary", "-aes-256-gcm", "-in", plain,
                    "-outform", "DER", "-out", encrypted, cert)
            restore(encrypted, key, Path(work) / "check.sqlite3")
            encrypted.replace(target)
    for old in sorted(folder.glob(f"{kind}-*.cms"))[:-14]:
        old.unlink()
    print(f"Verified backup {target}", flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["upgrade", "daily", "once", "restore"])
    parser.add_argument("paths", nargs="*", type=Path)
    args = parser.parse_args()
    if args.action == "restore":
        if len(args.paths) != 3:
            parser.error("restore needs ARCHIVE KEY NEW_DATABASE")
        restore(*args.paths)
    else:
        while True:
            snapshot(Path(os.environ["RAPID_AID_DB_PATH"]), Path("/backups"),
                     Path("/keys"), "upgrade" if args.action == "upgrade" else "daily")
            if args.action != "daily":
                break
            time.sleep(86400)
