"""Memory benchmark: peak RSS of a full collection (N synthetic listings) and of the API under load.

Usage: python scripts/membench.py --listings 400
Budgets (MB) match the systemd MemoryMax values (worker 160, api 110) with headroom.
"""

import argparse
import json
import os
import resource
import subprocess
import sys
import tempfile

BUDGET = {"worker": 120, "api": 90}
HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.join(HERE, "..", "backend")

WORKER = r"""
import sys, resource
sys.path.insert(0, sys.argv[1])
from acf import db, pipeline
from acf.config import Settings
from acf.providers.fixture import FixtureProvider
from acf.synthetic import SyntheticSite, SynCar
cars = [SynCar(str(10000+i), 2016 + i % 9, "Toyota", "RAV4", f"Hybrid G{i}", 40000 + i * 97, "Hybrid", 18000 + (i * 37) % 15000,
        features=["Adaptive Cruise Control", "Blind Spot Monitor", "Touchscreen", "AEB"] if i % 3 == 0 else ["Cruise Control"],
        description="Synthetic description " * 80) for i in range(int(sys.argv[3]))]
s = Settings(db_path=sys.argv[2], providers_enabled="fixture", allow_fixture_provider=True, http_min_interval_s=0)
conn = db.connect(s.db_path); db.migrate(conn)
p = FixtureProvider(SyntheticSite(cars))
for _ in range(2):
    pipeline.run_collection(conn, s, [p], kind="manual")
print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)
"""

API = r"""
import sys, resource
sys.path.insert(0, sys.argv[1])
from fastapi.testclient import TestClient
from acf import auth, db
from acf.api import create_app
from acf.config import Settings
s = Settings(db_path=sys.argv[2], providers_enabled="fixture", allow_fixture_provider=True)
app = create_app(s)
c = db.connect(s.db_path); code = auth.new_enrollment_code(c, 15); c.close()
tc = TestClient(app)
tok = tc.post("/api/v1/auth/enroll", json={"code": code}).json()["token"]
h = {"Authorization": "Bearer " + tok}
for _ in range(300):
    assert tc.get("/api/v1/cars", headers=h).status_code == 200
    tc.get("/api/v1/history", headers=h); tc.get("/api/v1/settings", headers=h)
import time as _t
t0 = _t.monotonic()
for _ in range(3):  # Refresh Now = instant re-filter inside the API process (owner 2026-12-07)
    assert tc.post("/api/v1/refresh", headers=h).json()["status"] == "succeeded"
print(f"refilter_s={(_t.monotonic() - t0) / 3:.2f}", file=sys.stderr)
print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024)
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listings", type=int, default=400)
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as td:
        dbp = os.path.join(td, "bench.db")
        out = {}
        out["worker"] = int(subprocess.check_output([sys.executable, "-c", WORKER, BACKEND, dbp, str(a.listings)]).split()[-1])
        out["api"] = int(subprocess.check_output([sys.executable, "-c", API, BACKEND, dbp]).split()[-1])
    ok = all(out[k] <= BUDGET[k] for k in BUDGET)
    print(json.dumps({"peak_rss_mb": out, "budget_mb": BUDGET, "ok": ok}))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
