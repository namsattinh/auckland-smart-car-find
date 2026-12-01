"""Live job progress for Refresh Now and the scheduled collection (docs/REQUIREMENTS.md §9).

Each job keeps a per-source record: status, items planned/done, changes, expired, errors and the measured time per
item. The ETA is computed ONLY from measured speed: a source needs at least MIN_SAMPLES finished items before it has an
estimate; until every running source has one, the job ETA is None ("estimating"). Nothing is invented.
Progress is persisted (scheduled_jobs.progress_json) at most every FLUSH_S seconds, so a reopened app (or a second
device) sees the same job, and the API serves it within the 3-5 s polling interval.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable

from acf import db

MIN_SAMPLES = 3
FLUSH_S = 2.0


class JobProgress:
    def __init__(self, db_path, job_id: str | None, kind: str, sources: dict[str, str], clock: Callable[[], float] = time.time):
        self.db_path, self.job_id, self.clock = db_path, job_id, clock
        self.lock = threading.Lock()
        self.started = clock()
        self.data: dict = {
            "kind": kind,
            "phase": "starting",
            "started_epoch": self.started,
            "sources": {
                sid: {
                    "name": name,
                    "status": "waiting",
                    "total": None,
                    "done": 0,
                    "changed": 0,
                    "expired": 0,
                    "errors": 0,
                    "new": 0,
                    "started_epoch": None,
                    "per_item_s": None,
                    "error": None,
                }
                for sid, name in sources.items()
            },
        }
        self._last_flush = 0.0

    # ---- updates (thread-safe) -------------------------------------------------------------------
    def source(self, sid: str, **kw) -> None:
        with self.lock:
            s = self.data["sources"][sid]
            if kw.get("status") == "running" and s["started_epoch"] is None:
                s["started_epoch"] = self.clock()
            for k, v in kw.items():
                if k in ("done", "changed", "expired", "errors", "new") and isinstance(v, str) and v == "+1":
                    s[k] += 1
                else:
                    s[k] = v
            if s["started_epoch"] is not None and s["done"] >= MIN_SAMPLES:
                s["per_item_s"] = (self.clock() - s["started_epoch"]) / s["done"]
        self.flush()

    def phase(self, phase: str) -> None:
        with self.lock:
            self.data["phase"] = phase
        self.flush(force=True)

    # ---- derived ---------------------------------------------------------------------------------
    def snapshot(self) -> dict:
        with self.lock:
            return summarize(json.loads(json.dumps(self.data)), self.clock())

    def flush(self, force: bool = False) -> None:
        if self.job_id is None:
            return
        now = self.clock()
        if not force and now - self._last_flush < FLUSH_S:
            return
        self._last_flush = now
        snap = self.snapshot()
        conn = db.connect(self.db_path)
        try:
            with db.tx(conn):
                conn.execute(
                    "UPDATE scheduled_jobs SET progress=?, progress_json=? WHERE id=?",
                    (progress_text(snap)[:200], json.dumps(snap), self.job_id),
                )
        finally:
            conn.close()


def summarize(data: dict, now: float) -> dict:
    """Totals, elapsed and ETA (seconds) from measured per-item speed; eta_s None while still estimating."""
    srcs = data["sources"].values()
    total = sum(s["total"] or 0 for s in srcs)
    known_total = all(s["total"] is not None for s in srcs if s["status"] != "skipped")
    done = sum(s["done"] for s in srcs)
    remaining: list[float] = []
    estimating = False
    for s in srcs:
        if s["status"] in ("done", "failed", "skipped"):
            continue
        if s["total"] is None or s["per_item_s"] is None:
            estimating = True
            continue
        remaining.append(max(0.0, (s["total"] - s["done"]) * s["per_item_s"]))  # measured pace x work left
    eta = (
        None if (estimating or (not remaining and data["phase"] not in ("finished",))) else (max(remaining) if remaining else 0.0)
    )
    if data["phase"] == "finished":
        eta = 0.0
    data.update(
        {
            "elapsed_s": round(now - data["started_epoch"], 1),
            "total": total if known_total else None,
            "done": done,
            "percent": round(100.0 * done / total, 1) if (known_total and total) else None,
            "eta_s": None if eta is None else round(eta, 0),
            "expected_finish_epoch": None if eta is None else round(now + eta, 0),
        }
    )
    return data


def progress_text(snap: dict) -> str:
    if snap["phase"] == "finished":
        return "Finished"
    parts = [f"{s['name']}: {s['done']}/{s['total'] if s['total'] is not None else '?'}" for s in snap["sources"].values()]
    eta = "estimating" if snap["eta_s"] is None else f"about {int(snap['eta_s'] // 60)} min {int(snap['eta_s'] % 60)} s left"
    return f"{snap['phase']}: " + "; ".join(parts) + f" ({eta})"


__all__ = ["JobProgress", "summarize", "progress_text", "MIN_SAMPLES"]
