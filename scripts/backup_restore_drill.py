"""Database backup and restore verification drill (SQLite dev / local verification)."""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_backup_restore_drill(
    source_db: Path = Path("data/kenya_price_intel.db"),
    backup_dir: Path = Path("data/backups"),
) -> dict[str, str | int | bool]:
    """Create a timestamped SQLite backup, verify SHA-256, and test restoring it."""
    if not source_db.is_file():
        raise FileNotFoundError(f"Source DB not found: {source_db}")

    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup_path = backup_dir / f"kpi_backup_{ts}.db"
    restore_path = backup_dir / f"kpi_restore_check_{ts}.db"

    # Use SQLite online backup API for consistency
    with closing(sqlite3.connect(source_db)) as src, closing(sqlite3.connect(backup_path)) as dst:
        src.backup(dst)

    backup_hash = sha256_file(backup_path)
    shutil.copy2(backup_path, restore_path)
    restore_hash = sha256_file(restore_path)

    with closing(sqlite3.connect(restore_path)) as conn:
        integrity = conn.execute("PRAGMA integrity_check;").fetchone()[0]
        price_count = conn.execute("SELECT COUNT(*) FROM price_records;").fetchone()[0]

    restore_path.unlink(missing_ok=True)
    return {
        "backup_file": backup_path.as_posix(),
        "backup_sha256": backup_hash,
        "hash_match": backup_hash == restore_hash,
        "integrity_check": str(integrity),
        "price_records_verified": int(price_count),
    }


if __name__ == "__main__":
    print(run_backup_restore_drill())
