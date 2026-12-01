"""Refresh / collection progress and ETA (docs/REQUIREMENTS.md §9): never an invented number."""

import json

from acf import jobs


class T:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_eta_is_estimating_until_measured_then_follows_the_measured_pace():
    clk = T()
    p = jobs.JobProgress(None, None, "refresh", {"a": "Source A", "b": "Source B"}, clock=clk)
    snap = p.snapshot()
    assert snap["eta_s"] is None and snap["percent"] is None  # nothing measured yet: "estimating"
    p.source("a", status="running", total=10)
    p.source("b", status="running", total=4)
    clk.t += 6
    for _ in range(3):
        p.source("a", done="+1")  # 3 items in 6 s -> 2 s/item, 7 left -> 14 s
    assert p.snapshot()["eta_s"] is None  # source B has no measurement yet -> still estimating
    for _ in range(3):
        p.source("b", done="+1")  # B: 3 items in 6 s -> 2 s/item, 1 left -> 2 s
    snap = p.snapshot()
    assert snap["eta_s"] == 14 and snap["total"] == 14 and snap["done"] == 6 and snap["percent"] == 42.9
    p.source("a", status="done")
    p.source("b", status="done")
    p.phase("finished")
    assert p.snapshot()["eta_s"] == 0


def test_progress_is_persisted_for_a_reopened_app(settings, conn):
    conn.execute("INSERT INTO scheduled_jobs(id, kind, status, requested_at) VALUES ('j','manual_refresh','running','x')")
    p = jobs.JobProgress(settings.db_path, "j", "refresh", {"a": "Source A"})
    p.source("a", status="running", total=5)
    p.phase("checking tracked listings")  # forced flush
    row = conn.execute("SELECT progress, progress_json FROM scheduled_jobs WHERE id='j'").fetchone()
    d = json.loads(row["progress_json"])
    assert d["sources"]["a"]["total"] == 5 and d["phase"] == "checking tracked listings"
    assert "estimating" in row["progress"]
