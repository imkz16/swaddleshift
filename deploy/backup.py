"""Back up the SwaddleShift SQLite database to Google Cloud Storage."""
import datetime as dt
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "swaddleshift.db"


def main() -> int:
    db_path = Path(os.environ.get("SWADDLE_DB") or DEFAULT_DB)
    bucket = os.environ.get("BACKUP_BUCKET", "").strip()

    if not bucket:
        print("Error: BACKUP_BUCKET environment variable is not set.", file=sys.stderr)
        return 1
    if not db_path.exists():
        print(f"Error: database file not found: {db_path}", file=sys.stderr)
        return 1

    stamp = dt.date.today().isoformat()
    dest = f"gs://{bucket}/swaddleshift-{stamp}.db"

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_db = Path(tmpdir) / f"swaddleshift-{stamp}.db"
        src_conn = sqlite3.connect(db_path)
        dst_conn = sqlite3.connect(tmp_db)
        try:
            with dst_conn:
                src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        try:
            subprocess.run(["gcloud", "storage", "cp", str(tmp_db), dest], check=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            print(f"Error uploading backup to {dest}: {exc}", file=sys.stderr)
            return 1

    print(f"Backed up {db_path} -> {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

