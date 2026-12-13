import re
import subprocess
from pathlib import Path

import pytest

from acf import backup, db

ROOT = Path(__file__).resolve().parents[2]


def test_backup_and_restore_roundtrip(conn, settings, tmp_path):
    conn.execute("UPDATE user_settings SET max_price_nzd=33333")
    gz = backup.backup(settings.db_path, settings.backup_dir)
    counts = backup.restore(gz, tmp_path / "restored.db")
    assert counts["user_settings"] == 1
    c = db.connect(tmp_path / "restored.db")
    assert c.execute("SELECT max_price_nzd FROM user_settings").fetchone()[0] == 33333


def test_restore_never_overwrites_and_detects_corruption(conn, settings, tmp_path):
    gz = backup.backup(settings.db_path, settings.backup_dir)
    with pytest.raises(FileExistsError):
        backup.restore(gz, settings.db_path)
    gz.write_bytes(gz.read_bytes()[:-10] + b"corrupted!")
    with pytest.raises(RuntimeError):
        backup.restore(gz, tmp_path / "x.db")


def test_backup_retention(conn, settings, monkeypatch):
    import itertools

    from acf import backup as b

    stamps = itertools.count()
    monkeypatch.setattr(
        b.db,
        "utcnow",
        lambda: __import__("datetime").datetime(2026, 1, 1, 0, 0, next(stamps) % 60, tzinfo=__import__("datetime").UTC),
    )
    for _ in range(5):
        b.backup(settings.db_path, settings.backup_dir, keep=3)
    assert len(list(settings.backup_dir.glob("acf-*.db.gz"))) == 3


def _tracked_files():
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    except Exception:
        out = []
    return [ROOT / f for f in out] or [
        p for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts and ".venv" not in p.parts
    ]


SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(smtp_password|api_key|secret|passwd)\s*=\s*['\"][^'\"\s]{8,}"),
    re.compile(r"ghp_[A-Za-z0-9]{30,}"),
    re.compile(r"\b[a-z]{4} [a-z]{4} [a-z]{4} [a-z]{4}\b(?=.*app password)", re.I),
]
ALLOWED_EMAIL = re.compile(
    r"(?i)@(([\w-]+\.)*example(\.[a-z]+)+|anthropic\.com|users\.noreply\.github\.com|localhost|x|y|auckland-smart-car-finder)\b"
)


def test_no_secrets_or_real_emails_committed():
    for f in _tracked_files():
        if f.suffix in (".png", ".jpg", ".ico", ".jar", ".gz", ".zip", ".apk", ".webp", ".ttf", ".whl", ".so") or not f.exists():
            continue
        text = f.read_text(errors="ignore")
        for pat in SECRET_PATTERNS:
            assert not pat.search(text), f"possible secret in {f}"
        for m in re.finditer(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}", text):
            if f.name.endswith((".lock", ".txt")) and "hash" in text[:200]:
                continue
            assert (
                ALLOWED_EMAIL.search(m.group(0))
                or "noreply" in m.group(0)
                or m.group(0).endswith(("trademe.co.nz", "@autotrader.co.nz"))
            ), f"{m.group(0)} in {f}"


def test_no_database_or_env_files_tracked():
    for f in _tracked_files():
        assert f.suffix not in (".db", ".sqlite", ".jks", ".keystore") and f.name != ".env", f
