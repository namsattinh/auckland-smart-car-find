"""Consistent SQLite backups (online backup API) with gzip + SHA-256, retention and a restore drill."""

from __future__ import annotations

import gzip
import hashlib
import shutil
import sqlite3
import tempfile
from pathlib import Path

from acf import db

KEEP = 14


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def backup(db_path: Path, out_dir: Path, keep: int = KEEP) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = db.utcnow().strftime("%Y%m%dT%H%M%SZ")
    with tempfile.TemporaryDirectory(dir=out_dir) as td:
        snap = Path(td) / "snap.db"
        src = sqlite3.connect(str(db_path))
        dst = sqlite3.connect(str(snap))
        with dst:
            src.backup(dst)
        src.close()
        ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
        dst.close()
        if ok != "ok":
            raise RuntimeError(f"integrity check failed on snapshot: {ok}")
        gz = out_dir / f"acf-{stamp}.db.gz"
        with open(snap, "rb") as fi, gzip.open(gz, "wb", compresslevel=6) as fo:
            shutil.copyfileobj(fi, fo)
    (out_dir / (gz.name + ".sha256")).write_text(f"{_sha(gz)}  {gz.name}\n")
    olds = sorted(out_dir.glob("acf-*.db.gz"))
    for old in olds[:-keep]:
        old.unlink(missing_ok=True)
        (out_dir / (old.name + ".sha256")).unlink(missing_ok=True)
    return gz


def restore(gz: Path, target: Path, *, verify_sha: bool = True) -> dict:
    """Restore a backup to `target` (must not exist: never overwrites a live DB). Returns table counts."""
    if target.exists():
        raise FileExistsError(f"{target} exists; restore to a new path, then swap with the service stopped")
    if verify_sha:
        side = gz.with_name(gz.name + ".sha256")
        expected = side.read_text().split()[0]
        if _sha(gz) != expected:
            raise RuntimeError("SHA-256 mismatch: backup is corrupt")
    with gzip.open(gz, "rb") as fi, open(target, "wb") as fo:
        shutil.copyfileobj(fi, fo)
    conn = sqlite3.connect(str(target))
    try:
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("restored DB failed integrity check")
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        return {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
    finally:
        conn.close()


def restore_drill(gz: Path, scratch_dir: Path) -> dict:
    with tempfile.TemporaryDirectory(dir=scratch_dir) as td:
        return restore(gz, Path(td) / "drill.db")
