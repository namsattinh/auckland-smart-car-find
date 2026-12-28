"""REST API (FastAPI). Versioned under /api/v1. OpenAPI at /api/v1/openapi.json.

Public: GET /api/v1/health, POST /api/v1/auth/enroll (rate-limited, one-time codes).
Everything else requires `Authorization: Bearer <device token>`.
"""

import contextlib
import hashlib
import json
import re
import secrets
import sqlite3
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import timedelta
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator

from acf import (
    __version__,
    areas,
    auth,
    db,
    exclusions,
    filters,
    imports,
    knowledge,
    market,
    mysearch,
    pipeline,
    shortlist,
    timeutil,
)
from acf import colour as colour_mod
from acf import regions as regions_mod
from acf.config import Settings, get_settings
from acf.providers.registry import UNAVAILABLE, build_providers
from acf.providers.trademe_email import TRACKING_HOST
from acf.worker import Worker

REFILTER_WAIT_S = 8.0  # a phone gives up after 20 s; the rest of a slow re-filter is polled

EMAIL_RX = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)
MAX_RECIPIENTS = 20


def validate_email(v: str) -> str:
    v = v.strip()
    if len(v) > 254 or not EMAIL_RX.match(v) or ".." in v:
        raise ValueError(f"invalid email address: {v!r}")
    return v


class SettingsIn(BaseModel):
    # no longer shown in the app (owner 2026-12-08: the price range is in the Cars filter); optional, kept as stored
    max_price_nzd: int | None = Field(default=None, ge=1000, le=1_000_000, description="Legacy maximum price")
    delivery_time: str = Field(description="HH:MM, 24-hour, Pacific/Auckland")
    auto_enabled: bool
    recipients: list[str] = Field(default_factory=list, max_length=MAX_RECIPIENTS)

    @field_validator("delivery_time")
    @classmethod
    def _time(cls, v: str) -> str:
        timeutil.parse_hhmm(v)
        return v

    @field_validator("recipients")
    @classmethod
    def _rcpts(cls, v: list[str]) -> list[str]:
        out, seen = [], set()
        for e in v:
            e = validate_email(e)
            if e.lower() in seen:
                raise ValueError(f"duplicate email address: {e}")
            seen.add(e.lower())
            out.append(e)
        return out


class OwnerPriceIn(BaseModel):
    price_nzd: int | None = Field(default=None, ge=1000, le=1_000_000)  # None clears the owner's price


class ImportIn(BaseModel):
    url: str = Field(min_length=10, max_length=500)
    title: str | None = Field(default=None, max_length=200)
    make: str | None = Field(default=None, max_length=40)
    model: str | None = Field(default=None, max_length=40)
    variant: str | None = Field(default=None, max_length=80)
    year: int | None = Field(default=None, ge=1990, le=2100)
    odometer_km: int | None = Field(default=None, ge=0, le=1_000_000)
    price_nzd: int | None = Field(default=None, ge=0, le=1_000_000)
    fuel: str | None = Field(default=None, max_length=20)
    location: str | None = Field(default=None, max_length=80)
    market: str | None = Field(default=None, pattern="^(JDM|NZ-new|unknown)$")
    notes: str | None = Field(default=None, max_length=2000)


class EnrollIn(BaseModel):
    code: str = Field(min_length=6, max_length=20)
    device_name: str = Field(default="Android device", max_length=60)


class RateLimiter:
    def __init__(self, limit: int, window_s: int):
        self.limit, self.window = limit, window_s
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True


def create_app(settings: Settings | None = None) -> FastAPI:
    s = settings or get_settings()
    providers = build_providers(s)
    include_syn = any(p.synthetic for p in providers)
    init = db.connect(s.db_path)
    db.migrate(init)
    with db.tx(init):
        pipeline.sync_sources(init, providers)
    knowledge.sync_to_db(init)
    init.close()

    app = FastAPI(
        title="Auckland Smart Car Finder API",
        version=__version__,
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs",
        redoc_url=None,
    )
    enroll_rl = RateLimiter(10, 3600)
    refresh_rl = RateLimiter(s.refresh_rate_limit_per_hour, 3600)
    public_write_rl = RateLimiter(120, 3600)  # public web visitors: filter/search changes per address per hour

    def get_conn():
        conn = db.connect(s.db_path, cross_thread=True)
        try:
            yield conn
        finally:
            conn.close()

    Conn = Annotated[sqlite3.Connection, Depends(get_conn)]

    def require_device(request: Request, conn: Conn) -> int:
        h = request.headers.get("authorization", "")
        token = h[7:].strip() if h.lower().startswith("bearer ") else None
        dev = auth.check_token(conn, token)
        if dev is None:
            raise HTTPException(401, "authentication required", headers={"WWW-Authenticate": "Bearer"})
        return dev

    Device = Annotated[int, Depends(require_device)]

    def optional_device(request: Request, conn: Conn) -> int | None:
        """Web version (owner 2026-12-07): no login. Cars, filters, My Search, Refresh Now, History and Guide are
        open to anyone who has the address (None = public visitor). Admin functions (e-mail recipients and time,
        app updates, diagnostics, imports, owner prices) still need an enrolled device token."""
        h = request.headers.get("authorization", "")
        token = h[7:].strip() if h.lower().startswith("bearer ") else None
        if token is None and s.public_web:
            return None  # public web visitor
        dev = auth.check_token(conn, token)
        if dev is None:  # a wrong or revoked token is still refused (the phone app re-enrolls)
            raise HTTPException(401, "authentication required", headers={"WWW-Authenticate": "Bearer"})
        return dev

    Viewer = Annotated[int | None, Depends(optional_device)]

    def _client_ip(request: Request) -> str:
        xff = request.headers.get("x-forwarded-for", "")
        return xff.split(",")[-1].strip() if xff else (request.client.host if request.client else "?")

    def _shown(car: dict, dev: int | None, mk: dict | None = None) -> dict:
        """Trade Me click-tracking links stay private (authenticated, user-click only): hidden from public visitors.
        With ``mk`` (acf.market.reference) the price-vs-market note is added (owner 2026-12-11)."""
        if mk is not None and car.get("id") is not None:
            car = car | market.note(mk, car["id"])
        if dev is None and car.get("url"):
            try:
                host = (urlsplit(car["url"]).hostname or "").lower()
            except ValueError:
                host = TRACKING_HOST
            if host == TRACKING_HOST or (car.get("source") == "autotrader_email"):
                car = car | {"url": None}  # e-mail alert links: owner only (AutoTrader 2026-12-13)
        return car

    def _public_write(dev: int | None, request: Request) -> None:
        if dev is None and not public_write_rl.allow(_client_ip(request)):
            raise HTTPException(429, "too many changes; try again later")

    @app.exception_handler(ValueError)
    async def _value_error(_req, exc: ValueError):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.middleware("http")
    async def _headers(request: Request, call_next):
        resp = await call_next(request)
        # API answers are never cached; the web app's static files are revalidated (ETag) so a release shows at once
        resp.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        return resp

    # ---- public --------------------------------------------------------------------------------
    @app.get("/api/v1/health")
    def health(conn: Conn):
        ok = conn.execute("SELECT 1").fetchone()[0] == 1
        last = conn.execute(
            "SELECT status, finished_at FROM collection_runs WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return {
            "status": "ok" if ok else "degraded",
            "version": __version__,
            "schema": db.schema_version(conn),
            "last_collection_status": last[0] if last else None,
            "last_collection_at": last[1] if last else None,
        }

    @app.post("/api/v1/auth/enroll")
    def enroll(body: EnrollIn, request: Request, conn: Conn):
        ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "?").split(",")[-1].strip()
        if not enroll_rl.allow(ip):
            raise HTTPException(429, "too many enrollment attempts; try again later")
        token = auth.enroll(conn, body.code, body.device_name)
        if not token:
            raise HTTPException(400, "invalid or expired enrollment code")
        return {"token": token}

    # ---- private -------------------------------------------------------------------------------
    def _worker(conn) -> Worker:
        return Worker(conn, s, providers)

    def _refresh_status(conn) -> dict | None:
        r = conn.execute("SELECT * FROM scheduled_jobs ORDER BY requested_at DESC LIMIT 1").fetchone()
        return _job(r) if r else None

    def _job(r) -> dict:
        return {
            "job_id": r["id"],
            "kind": r["kind"],
            "status": r["status"],
            "requested_at": r["requested_at"],
            "started_at": r["started_at"],
            "finished_at": r["finished_at"],
            "progress": r["progress"],
            # live per-source status, measured speed and ETA (None while estimating); see acf/jobs.py
            "detail": json.loads(r["progress_json"]) if r["progress_json"] else None,
            "error": r["error"],
        }

    refilter_lock = threading.Lock()  # one re-filter at a time; requests queue behind it
    refilter_counts: dict[str, tuple[dict, float]] = {}  # job id -> (counts, seconds), for the waiting request

    def _refilter_run(jid: str, what: str) -> None:
        c = db.connect(s.db_path, cross_thread=True)
        try:
            with refilter_lock:
                t0 = time.monotonic()
                with db.tx(c):
                    c.execute("UPDATE scheduled_jobs SET status='running', started_at=? WHERE id=?", (db.now_iso(), jid))
                try:
                    counts = pipeline.reevaluate_all(c, s, providers, db.utcnow(), None, fast=True)
                except Exception as e:  # noqa: BLE001 - reported on the job, never lost
                    with db.tx(c):
                        c.execute(
                            "UPDATE scheduled_jobs SET status='failed', finished_at=?, error=? WHERE id=?",
                            (db.now_iso(), f"{type(e).__name__}: {e}"[:300], jid),
                        )
                    return
                took = round(time.monotonic() - t0, 2)
                with db.tx(c):
                    c.execute(
                        "UPDATE scheduled_jobs SET status='succeeded', finished_at=?, progress=? WHERE id=?",
                        (db.now_iso(), f"{what}: filters re-applied to the stored listings in {took} s", jid),
                    )
                if len(refilter_counts) > 50:
                    refilter_counts.clear()
                refilter_counts[jid] = (counts, took)
        finally:
            c.close()

    def _refilter_now(conn, what: str) -> dict:
        """Owner decision 2026-12-07: Refresh Now, filter Update and My Car Search changes only re-apply the filters
        to the data already on the server (latest daily search) - no website is opened. The daily search discovers
        new cars and re-verifies every tracked listing; e-mailed cars are re-checked before sending.

        Owner report 2026-12-12: on the 1/8-OCPU VM a re-filter of every stored car takes ~15 s, longer than a phone
        waits. It now runs in a background thread; the request waits up to REFILTER_WAIT_S and returns the job,
        finished or still running (the app then polls /refresh/{id}, as for any running job)."""
        now = db.now_iso()
        jid = str(uuid.uuid4())
        with db.tx(conn):
            conn.execute(
                "INSERT INTO scheduled_jobs(id, kind, status, requested_at, progress) VALUES (?,?,?,?,?)",
                (jid, "refilter", "queued", now, f"{what}: re-applying the filters to the stored listings"),
            )
        t = threading.Thread(target=_refilter_run, args=(jid, what), name=f"refilter-{jid[:8]}", daemon=True)
        t.start()
        t.join(timeout=REFILTER_WAIT_S)
        r = conn.execute("SELECT * FROM scheduled_jobs WHERE id=?", (jid,)).fetchone()
        counts, took = refilter_counts.pop(jid, (None, None))
        return {**_job(r), "created": True, "reevaluated": counts, "reevaluated_in_s": took}

    @app.get("/api/v1/me")
    def me(dev: Device):
        return {"device_id": dev}

    @app.get("/api/v1/cars")
    def cars(dev: Viewer, conn: Conn):
        now = db.utcnow()
        lists = pipeline.current_lists(conn, s, now, include_synthetic=include_syn)
        rows = lists["confirmed"]  # retain every qualifying vehicle; daily searches add, they do not replace
        source_names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM listing_sources")}

        picked = shortlist.ids(conn)
        since = pipeline.last_full_search_started(conn)  # first seen in the latest daily search -> "new" (blue)
        unverified = pipeline.unverified_listings(conn, s, now, include_synthetic=include_syn)
        my = mysearch.matches(conn, s, now, include_synthetic=include_syn)
        unknown_avail = pipeline.availability_unknown_listings(
            conn,
            s,
            now,
            include_synthetic=include_syn,
            exclude_ids={r["id"] for part in (rows, lists["potential"]) for r in part},
        )
        shown_ids = [r["id"] for part in (rows, unverified, my, lists["potential"], unknown_avail) for r in part]
        mk = market.reference(conn, include_syn, ids=shown_ids)

        def public_car(row: dict) -> dict:
            extra = {
                "source_name": source_names.get(row["source_id"], row["source_id"]),
                "shortlisted": row["id"] in picked,
                "is_new": bool(since and row.get("first_seen_at") and row["first_seen_at"] >= since),
            }
            return _shown(pipeline.car_public(row) | extra, dev, mk)

        last_ok = conn.execute(
            "SELECT finished_at FROM collection_runs WHERE status IN ('succeeded','partial') ORDER BY id DESC LIMIT 1"
        ).fetchone()
        last = conn.execute(
            "SELECT status, error, finished_at FROM collection_runs WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return {
            "count": len(rows),
            "confirmed_total": len(lists["confirmed"]),  # every currently verified qualifying match is returned
            "cars": [public_car(r) for r in rows],  # all confirmed matches with human-readable source names
            "unverified": [
                public_car(r)
                | {
                    "status": r["status"],
                    "status_reason": r["status_reason"],
                    "last_checked_at": r["last_checked_at"],
                    "source_name": source_names.get(r["source_id"], r["source_id"]),
                }
                for r in unverified
            ],
            "unverified_count": len(unverified),
            # "chưa rõ còn bán": same list, labelled; not confirmed, potential or e-mailed; not in any total above
            "availability_unknown": [
                public_car(r) | {"availability_reasons": json.loads(r["reasons_json"] or "[]")} for r in unknown_avail
            ],
            "availability_unknown_count": len(unknown_avail),
            "potential_count": len(lists["potential"]),
            "potential_total": len(lists["potential"]),  # every potential match is returned
            "my_search": [public_car(r) | {"matched_searches": r["matched_searches"]} for r in my],
            "potential": [public_car(r) for r in lists["potential"]],
            "last_successful_update_utc": last_ok[0] if last_ok else None,
            "last_successful_update_local": timeutil.fmt_local(db.parse_iso(last_ok[0])) if last_ok else None,
            "last_full_search_local": timeutil.fmt_local(db.parse_iso(lf)) if (lf := pipeline.last_full_search(conn)) else None,
            "last_run_status": last[0] if last else None,
            "last_run_error": last[1] if last else None,
            "schedule": _worker(conn).next_scheduled(),
            "refresh": _refresh_status(conn),
            "verified_within_hours": s.verify_max_age_hours,
        }

    @app.get("/api/v1/cars/{listing_id}")
    def car(listing_id: int, dev: Viewer, conn: Conn):
        r = conn.execute(
            "SELECT l.*, m.classification, m.reasons_json FROM vehicle_listings l LEFT JOIN vehicle_matching_results m ON m.listing_id=l.id WHERE l.id=?",
            (listing_id,),
        ).fetchone()
        if not r or (r["is_synthetic"] and not include_syn):
            raise HTTPException(404, "not found")
        specs = [
            dict(x)
            for x in conn.execute(
                "SELECT feature, status, source, evidence, confidence, verified_at FROM vehicle_specifications WHERE listing_id=?",
                (listing_id,),
            )
        ]
        d = _shown(pipeline.car_public(dict(r)), dev)
        d.update(
            status=r["status"],
            status_reason=r["status_reason"],
            classification=r["classification"],
            reasons=json.loads(r["reasons_json"] or "[]"),
            equipment=specs,
            location=r["location"],
            dealer=r["dealer"],
        )
        return d

    def _settings_out(conn) -> dict:
        us = pipeline.user_settings(conn)
        rc = [r[0] for r in conn.execute("SELECT email FROM email_recipients ORDER BY id")]
        return {
            "max_price_nzd": us["max_price_nzd"],
            "delivery_time": us["delivery_time"],
            "timezone": "Pacific/Auckland",
            "auto_enabled": us["auto_enabled"],
            "recipients": rc,
            "updated_at": us["updated_at"],
            "schedule": _worker(conn).next_scheduled(),
            "email_sender_configured": s.email_configured,
        }

    @app.get("/api/v1/settings")
    def get_settings_ep(dev: Device, conn: Conn):
        return _settings_out(conn)

    @app.put("/api/v1/settings")
    def put_settings(body: SettingsIn, dev: Device, conn: Conn):
        before = pipeline.user_settings(conn)
        if body.max_price_nzd is None:  # the app no longer sends it (owner 2026-12-08)
            body.max_price_nzd = before["max_price_nzd"]
        with db.tx(conn):
            conn.execute(
                "UPDATE user_settings SET max_price_nzd=?, delivery_time=?, auto_enabled=?, updated_at=? WHERE id=1",
                (body.max_price_nzd, body.delivery_time, int(body.auto_enabled), db.now_iso()),
            )
            conn.execute("DELETE FROM email_recipients")
            for e in body.recipients:
                conn.execute("INSERT INTO email_recipients(email, created_at) VALUES (?,?)", (e, db.now_iso()))
            if before["delivery_time"] != body.delivery_time or before["auto_enabled"] != body.auto_enabled:
                db.kv_set(conn, "schedule_changed_at", db.now_iso())
            db.event(
                conn,
                "settings",
                f"settings saved by device {dev}: price={body.max_price_nzd}, time={body.delivery_time}, auto={body.auto_enabled}, recipients={len(body.recipients)}",
            )
        if before["max_price_nzd"] != body.max_price_nzd:
            pipeline.reevaluate_all(conn, s, providers, db.utcnow(), None)  # no network; re-applies the budget
        return _settings_out(conn)

    # ---- owner filter (Cars tab check-box lists + Update) ----------------------------------------
    def _filters_out(conn) -> dict:
        us = pipeline.user_settings(conn)
        saved = db.kv_get(conn, "saved_filters")
        return {
            "filters": filters.load(us["filters_json"], s.min_year),
            "defaults": filters.defaults(s.min_year),
            # owner 2026-12-07: the filter kept with Save; the app re-applies it when opened (survives app updates)
            "saved": filters.load(json.dumps(saved), s.min_year) if saved else None,
            "choices": {
                "bodies": [{"id": k, "label": v} for k, v in filters.BODIES.items()],
                "min_sizes": [{"id": k, "label": v} for k, v in filters.MIN_SIZES.items()],
                "seats": [{"id": k, "label": k} for k in filters.SEATS],
                "fuels": [{"id": k, "label": v} for k, v in filters.FUELS.items()],
                "options": [{"id": k, "label": v} for k, v in filters.OPTIONS.items()],
                "origins": [{"id": k, "label": v} for k, v in filters.ORIGINS.items()],
                "regions": [{"id": k, "label": v} for k, v in regions_mod.REGIONS.items()],
                "engine_sizes": [{"id": k, "label": f"{k} L or larger"} for k in filters.ENGINE_SIZES],
                "colours": [{"id": k, "label": v} for k, v in colour_mod.BASIC.items()],
                "colour_modes": [{"id": "include", "label": "Include"}, {"id": "exclude", "label": "Exclude"}],
            },
            "fixed_rules": {
                "region": "Auckland",
                "max_price_nzd": pipeline.effective_max_price(us, s.min_year),
                "colour": "the filter's colour list: Include = only the ticked colours (Any = all), Exclude = not the ticked colours (default black, blue)",
                "verified_within_hours": s.verify_max_age_hours,
            },
        }

    @app.get("/api/v1/filters")
    def filters_get(dev: Viewer, conn: Conn):
        return _filters_out(conn)

    @app.put("/api/v1/filters")
    def filters_put(body: dict, dev: Viewer, conn: Conn, request: Request):
        """Update: save the selection and re-apply it to every stored listing now (seconds, no website opened).
        New cars and fresh availability come from the daily search."""
        _public_write(dev, request)
        try:
            f = filters.validate(body.get("filters", body), this_year=db.utcnow().year)
        except filters.FilterError as e:
            raise HTTPException(422, f"invalid filter: {e}") from None
        with db.tx(conn):
            conn.execute("UPDATE user_settings SET filters_json=?, updated_at=? WHERE id=1", (json.dumps(f), db.now_iso()))
            if body.get("save") is True:  # Save button: keep this filter for the next app start / update
                db.kv_set(conn, "saved_filters", f)
            db.event(
                conn,
                "settings",
                f"filters {'saved' if body.get('save') is True else 'updated'} by {f'device {dev}' if dev else 'web'}: {json.dumps(f)}",
            )
        job = _refilter_now(conn, "Update")
        return {
            **_filters_out(conn),
            "reevaluated": job.pop("reevaluated"),
            "reevaluated_in_s": job.pop("reevaluated_in_s"),
            "job": job,
        }

    # ---- My Car Search -----------------------------------------------------------------------------
    @app.get("/api/v1/catalog")
    def catalog_get(dev: Viewer, conn: Conn):
        return {
            "makes": mysearch.catalog(conn),
            "bodies": [{"id": k, "label": filters.BODIES[k]} for k in mysearch.BODIES],
            "fuels": [{"id": k, "label": v} for k, v in mysearch.FUELS.items()],
            "conditions": ["any", "used", "new"],
        }

    @app.get("/api/v1/searches")
    def searches_list(dev: Viewer, conn: Conn):
        return {"searches": mysearch.list_searches(conn), "max": mysearch.MAX_SEARCHES}

    def _search_saved(conn, saved: dict) -> dict:
        job = _refilter_now(conn, "My Car Search")
        job.pop("reevaluated"), job.pop("reevaluated_in_s")
        return {"search": saved, "job": job}

    @app.post("/api/v1/searches", status_code=201)
    def searches_create(body: dict, dev: Viewer, conn: Conn, request: Request):
        _public_write(dev, request)
        try:
            saved = mysearch.save(conn, body)
        except mysearch.SearchError as e:
            raise HTTPException(422, f"invalid search: {e}") from None
        return _search_saved(conn, saved)

    @app.put("/api/v1/searches/{search_id}")
    def searches_update(search_id: int, body: dict, dev: Viewer, conn: Conn, request: Request):
        _public_write(dev, request)
        try:
            saved = mysearch.save(conn, body, search_id)
        except mysearch.SearchError as e:
            raise HTTPException(422, f"invalid search: {e}") from None
        except KeyError:
            raise HTTPException(404, "not found") from None
        return _search_saved(conn, saved)

    @app.delete("/api/v1/searches/{search_id}")
    def searches_delete(search_id: int, dev: Viewer, conn: Conn, request: Request):
        _public_write(dev, request)
        if not mysearch.delete(conn, search_id):
            raise HTTPException(404, "not found")
        return {"deleted": search_id}

    # Owner 2026-12-09: "Exclude" in the My Search tab. Names typed here hide every car with that name from all lists
    # and from the e-mail; removing a name shows the cars again (nothing is deleted).
    def _exclusions_out(conn) -> dict:
        return {"exclusions": exclusions.summary(conn, include_synthetic=include_syn), "max": exclusions.MAX_NAMES}

    @app.get("/api/v1/exclusions")
    def exclusions_get(dev: Viewer, conn: Conn):
        return _exclusions_out(conn)

    # Owner 2026-12-09: "Listing limit: [30] days" in the Cars tab. Cars first seen longer ago are hidden.
    def _age_out(conn) -> dict:
        return {
            "days": exclusions.max_age_days(conn),
            "default": exclusions.DEFAULT_AGE_DAYS,
            "max": exclusions.MAX_AGE_DAYS,
            "hidden": exclusions.too_old(conn, include_synthetic=include_syn),
        }

    @app.get("/api/v1/listing-limit")
    def listing_limit_get(dev: Viewer, conn: Conn):
        return _age_out(conn)

    @app.put("/api/v1/listing-limit")
    def listing_limit_put(body: dict, dev: Viewer, conn: Conn, request: Request):
        _public_write(dev, request)
        try:
            exclusions.set_max_age_days(conn, body.get("days"))
        except exclusions.ExclusionError as e:
            raise HTTPException(422, str(e)) from None
        return _age_out(conn)

    @app.post("/api/v1/exclusions")
    def exclusions_add(body: dict, dev: Viewer, conn: Conn, request: Request):
        _public_write(dev, request)
        try:
            exclusions.add(conn, str(body.get("name") or ""))
        except exclusions.ExclusionError as e:
            raise HTTPException(422, f"invalid name: {e}") from None
        return _exclusions_out(conn)

    @app.post("/api/v1/exclusions/remove")
    def exclusions_remove(body: dict, dev: Viewer, conn: Conn, request: Request):
        _public_write(dev, request)
        names = body.get("names")
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            raise HTTPException(422, "names must be a list of strings")
        exclusions.remove(conn, names)
        return _exclusions_out(conn)

    @app.get("/api/v1/mysearch")
    def mysearch_matches(dev: Viewer, conn: Conn):
        rows = mysearch.matches(conn, s, db.utcnow(), include_synthetic=include_syn)
        picked = shortlist.ids(conn)
        since = pipeline.last_full_search_started(conn)
        mk = market.reference(conn, include_syn, ids=[r["id"] for r in rows])
        items = [
            _shown(pipeline.car_public(r), dev, mk)
            | {
                "matched_searches": r["matched_searches"],
                "shortlisted": r["id"] in picked,
                "is_new": bool(since and r.get("first_seen_at") and r["first_seen_at"] >= since),
            }
            for r in rows
        ]
        return {"total": len(items), "shown": len(items), "items": items}

    # ---- Shortlist (owner 2026-12-07): ticked cars, shared by web and app, re-checked regularly ----------------
    @app.get("/api/v1/shortlist")
    def shortlist_get(dev: Viewer, conn: Conn):
        cars = shortlist.items(conn, include_synthetic=include_syn)
        mk = market.reference(conn, include_syn, ids=[c["id"] for c in cars])
        items = [_shown(c, dev, mk) for c in cars]
        last = db.kv_get(conn, "shortlist_last_check")
        return {
            "items": items,
            "total": len(items),
            "max_items": shortlist.MAX_ITEMS,
            "checked_with_daily_search": True,
            "next_check_local": _worker(conn).next_scheduled().get("next_delivery_local"),
            "last_check_local": timeutil.fmt_local(db.parse_iso(last)) if last else None,
        }

    @app.put("/api/v1/shortlist/{listing_id}")
    def shortlist_add(listing_id: int, dev: Viewer, conn: Conn, request: Request):
        _public_write(dev, request)
        try:
            added = shortlist.add(conn, listing_id)
        except shortlist.ShortlistError as e:
            raise HTTPException(404 if "unknown" in str(e) else 422, str(e)) from None
        return {"listing_id": listing_id, "shortlisted": True, "added": added}

    @app.delete("/api/v1/shortlist/{listing_id}")
    def shortlist_remove(listing_id: int, dev: Viewer, conn: Conn, request: Request):
        _public_write(dev, request)
        return {"listing_id": listing_id, "shortlisted": False, "removed": shortlist.remove(conn, listing_id)}

    @app.post("/api/v1/refresh", status_code=202)
    def refresh(dev: Viewer, conn: Conn, request: Request):
        if not refresh_rl.allow(f"dev{dev}" if dev is not None else f"ip{_client_ip(request)}"):
            raise HTTPException(429, "refresh limit reached; try again later")
        job = _refilter_now(conn, "Refresh Now")
        job.pop("reevaluated"), job.pop("reevaluated_in_s")
        return job

    @app.get("/api/v1/refresh/{job_id}")
    def refresh_status(job_id: str, dev: Viewer, conn: Conn):
        r = conn.execute("SELECT * FROM scheduled_jobs WHERE id=?", (job_id,)).fetchone()
        if not r:
            raise HTTPException(404, "job not found")
        return _job(r)

    @app.get("/api/v1/history")
    def history(dev: Viewer, conn: Conn, limit: int = 30):
        limit = max(1, min(limit, 200))
        rows = conn.execute(
            """SELECT r.*, d.status AS email_status, d.email_summary, d.note AS report_note
               FROM collection_runs r LEFT JOIN daily_reports d ON d.run_id = r.id WHERE r.kind != 'catchup'
               ORDER BY r.id DESC LIMIT ?""",
            (limit,),
        ).fetchall()
        out = []
        for r in rows:
            start = db.parse_iso(r["started_at"])
            out.append(
                {
                    "run_id": r["id"],
                    "kind": r["kind"],
                    "status": r["status"],
                    "started_local": timeutil.fmt_local(start),
                    "started_utc": r["started_at"],
                    "finished_local": timeutil.fmt_local(db.parse_iso(r["finished_at"])),
                    "finished_utc": r["finished_at"],
                    "listings_collected": r["listings_collected"],
                    "confirmed_matches": r["confirmed_matches"],
                    "potential_matches": r["potential_matches"],
                    "removed_listings": r["removed_listings"],
                    "providers_ok": r["providers_ok"],
                    "providers_failed": r["providers_failed"],
                    "duration_s": r["duration_s"],
                    "checked": r["checked"],
                    "changed": r["changed"],
                    "errors": r["errors"],
                    "error": r["error"],
                    "email_status": r["email_status"] or ("not applicable (manual refresh)" if r["kind"] == "manual" else None),
                    "email_summary": json.loads(r["email_summary"]) if r["email_summary"] else None,
                    "note": r["report_note"],
                }
            )
        reports = [
            dict(x)
            for x in conn.execute(
                "SELECT report_date, delivery_at_utc, status, email_summary, note FROM daily_reports ORDER BY report_date DESC LIMIT ?",
                (limit,),
            )
        ]
        return {"runs": out, "daily_reports": reports}

    @app.get("/api/v1/emails")
    def emails(dev: Device, conn: Conn, limit: int = 50):
        rows = conn.execute(
            "SELECT report_date, recipient, status, attempts, last_error, updated_at FROM email_deliveries ORDER BY id DESC LIMIT ?",
            (max(1, min(limit, 500)),),
        )
        return {
            "deliveries": [dict(r) for r in rows],
            "note": "'accepted' means the sending server accepted the message; inbox delivery is not confirmed.",
        }

    @app.get("/api/v1/providers")
    def providers_ep(dev: Viewer, conn: Conn):
        rows = [dict(r) for r in conn.execute("SELECT * FROM listing_sources ORDER BY availability DESC, id")]
        if not include_syn:
            rows = [r for r in rows if r["id"] != "fixture"]
        return {
            "sources": rows,
            "complete_market_coverage": False,
            "note": "Coverage is limited to the working sources listed; it is not the complete Auckland market.",
            "unavailable_count": len(UNAVAILABLE),
        }

    @app.get("/api/v1/about")
    def about(dev: Viewer, conn: Conn):
        """Live facts for the app's Guide tab (Vietnamese text in the app). Nothing here is hard-coded in the app:
        limits, price, times, sources and their real status come from the server."""
        from acf import scoring
        from acf.providers.registry import UNAVAILABLE as UNAV

        us = pipeline.user_settings(conn)
        rows = [dict(r) for r in conn.execute("SELECT * FROM listing_sources ORDER BY availability DESC, id")]
        if not include_syn:
            rows = [r for r in rows if r["id"] != "fixture"]
        reasons = {u.id: u.reason for u in UNAV}
        keep = (
            "id",
            "name",
            "base_url",
            "availability",
            "coverage_note",
            "last_success_at",
            "last_listing_count",
            "last_error",
            "last_error_at",
        )
        for r in rows:  # retired after failing several daily searches in a row (owner 2026-12-11)
            if r.get("retired_at") and r["availability"] == "working":
                r["availability"] = "retired"
        sources = [{k: r.get(k) for k in keep} | {"reason": reasons.get(r["id"]) or r.get("retired_reason")} for r in rows]
        tm_configured = any(p.id == "trademe_email" for p in providers)
        tm_row = next((r for r in rows if r["id"] == "trademe_email"), None)

        def last_run(kinds: tuple[str, ...]):
            r = conn.execute(
                f"SELECT kind, status, started_at, finished_at, duration_s, checked, changed, removed_listings, errors FROM collection_runs "
                f"WHERE finished_at IS NOT NULL AND kind IN ({','.join('?' * len(kinds))}) ORDER BY id DESC LIMIT 1",
                kinds,
            ).fetchone()
            return dict(r) if r else None

        ref = knowledge.reference_vehicle()
        return {
            "criteria": {
                "region": "Auckland",
                "filters": filters.load(us["filters_json"], s.min_year),
                "filter_defaults": filters.defaults(s.min_year),
                "max_price_nzd": pipeline.effective_max_price(us, s.min_year),
                "default_max_price_nzd": 35000,
                "price_rule": "advertised price, From/To in the Cars filter; whether it includes on-road costs is ignored",
                "colour_rule": "the Cars-tab filter's colour list (include/exclude 7 basic colours; default exclude black and blue) applies everywhere incl. My Car Search",
                "reference_vehicle": {k: ref[k] for k in ("name", "length_mm", "wheelbase_mm", "luggage_l")},
                "verified_within_hours": s.verify_max_age_hours,
                "presend_verify_minutes": s.pre_send_verify_max_age_minutes,
                "confirmed_shown": s.confirmed_shown,  # daily email limit only; app list is uncapped
                "potential_shown": s.potential_shown,  # daily email limit only; app list is uncapped
                "result_list_policy": "all currently verified active matches; newly found cars are added, with no daily replacement or result-count cap",
                "email_only_when_confirmed": s.email_only_when_confirmed,
                "delivery_time_local": us["delivery_time"],
                "auto_enabled": us["auto_enabled"],
                "score_weights": scoring.WEIGHTS,
                "rate_limit_seconds": s.http_min_interval_s,
                "parallel_sources": s.max_parallel_sources,
            },
            "sources": sources,
            # owner 2026-12-11: the Guide lists the sources grouped by yard suburb, nearest to home first
            "home_suburb": areas.HOME,
            "source_areas": areas.grouped(
                [
                    (r["id"], r["name"])
                    for r in rows
                    if r["availability"] == "working" and r["id"] not in ("trademe_email", "autotrader_email")
                ]
            ),
            "trademe": {
                "status": "active" if tm_configured else "awaiting_owner_setup",
                "last_success_at": tm_row["last_success_at"] if tm_row else None,
                "last_listing_count": tm_row["last_listing_count"] if tm_row else None,
                "messages_processed": conn.execute("SELECT count(*) FROM trademe_messages WHERE status='processed'").fetchone()[
                    0
                ],
                "archive": s.trademe_archive,
                "trash_mode": s.trademe_trash_mode,
                "trash_after_days": 30,
                "poll_minutes": s.trademe_poll_minutes,
                "processed_label": "CarFinder/Processed",
                "coverage": "partial",  # Trade Me shows at most 10 listings per alert e-mail
                "max_listings_per_email": 10,
                "saved_searches_seen": conn.execute("SELECT count(DISTINCT subject_hash) FROM trademe_messages").fetchone()[0],
            },
            "timings": {"last_refresh": last_run(("refresh",)), "last_search": last_run(("scheduled", "manual"))},
            "my_search_count": len(mysearch.list_searches(conn)),
            "complete_market_coverage": False,
        }

    @app.get("/api/v1/diagnostics")
    def diagnostics(dev: Device, conn: Conn):
        """Source diagnostics (v3.3.0): per source the last attempt/success, the counts of the latest run that included
        it (discovered/checked/new/changed/expired/errors/skipped/deferred), what is stored now, freshness and dedupe;
        the incoming Trade Me alert mailbox (messages, archive, trash audit, late-arrival poll) and the outgoing daily
        report. Never contains tracking links, mailbox addresses or credentials."""
        now = db.utcnow()
        fresh_cut = db.iso(now - timedelta(hours=s.verify_max_age_hours))
        runs = conn.execute(
            "SELECT id, kind, status, started_at, finished_at, sources_json FROM collection_runs WHERE sources_json IS NOT NULL ORDER BY id DESC LIMIT 60"
        ).fetchall()
        rows = [dict(r) for r in conn.execute("SELECT * FROM listing_sources ORDER BY availability DESC, id")]
        if not include_syn:
            rows = [r for r in rows if r["id"] != "fixture"]
        out = []
        for r in rows:
            sid = r["id"]
            last = None
            for run in runs:
                src = json.loads(run["sources_json"] or "{}").get(sid)
                if src:
                    keep = (
                        "status",
                        "discovered",
                        "total",
                        "done",
                        "new",
                        "changed",
                        "expired",
                        "errors",
                        "skipped_unchanged",
                        "deferred",
                        "error",
                    )
                    last = {
                        "run_id": run["id"],
                        "kind": run["kind"],
                        "run_status": run["status"],
                        "started_local": timeutil.fmt_local(db.parse_iso(run["started_at"])),
                        **{k: src.get(k) for k in keep},
                    }
                    break
            stored = dict(
                conn.execute(
                    "SELECT count(*) AS total, sum(status='active') AS active, sum(status='active' AND verified_at >= ?) AS fresh,"
                    " max(verified_at) AS newest FROM vehicle_listings WHERE source_id=?",
                    (fresh_cut, sid),
                ).fetchone()
            )
            deduped = conn.execute(
                "SELECT count(*) FROM vehicle_listings a WHERE a.source_id=? AND a.status='active' AND a.vehicle_id IS NOT NULL"
                " AND EXISTS (SELECT 1 FROM vehicle_listings b WHERE b.vehicle_id=a.vehicle_id AND b.source_id!=a.source_id)",
                (sid,),
            ).fetchone()[0]
            out.append(
                {
                    "id": sid,
                    "name": r["name"],
                    "availability": r["availability"],
                    "coverage_note": r["coverage_note"],
                    "last_success_local": timeutil.fmt_local(db.parse_iso(r["last_success_at"])),
                    "last_error": r["last_error"],
                    "last_error_local": timeutil.fmt_local(db.parse_iso(r["last_error_at"])),
                    "last_run": last,
                    "stored_total": stored["total"] or 0,
                    "stored_active": stored["active"] or 0,
                    "fresh_active": stored["fresh"] or 0,
                    "newest_verified_local": timeutil.fmt_local(db.parse_iso(stored["newest"])),
                    "deduplicated": deduped,
                }
            )
        tm = None
        if any(p.id == "trademe_email" for p in providers) or conn.execute("SELECT 1 FROM trademe_messages LIMIT 1").fetchone():
            counts = {k: v for k, v in conn.execute("SELECT status, count(*) FROM trademe_messages GROUP BY status").fetchall()}
            agg = conn.execute(
                "SELECT count(*), sum(archived_at IS NOT NULL), sum(trashed_at IS NOT NULL), max(sent_at), sum(listings_found)"
                " FROM trademe_messages"
            ).fetchone()
            audit = db.kv_get(conn, "trademe_email_last_audit") or {}
            poll = db.kv_get(conn, "trademe_last_poll_result") or {}
            unique_ids: set[str] = set()
            for (ids,) in conn.execute("SELECT listing_ids_json FROM trademe_messages"):  # small table (≤ ~30 days)
                with contextlib.suppress(ValueError, TypeError):
                    unique_ids.update(json.loads(ids or "[]"))
            tm = {
                "configured": any(p.id == "trademe_email" for p in providers),
                "messages_total": agg[0] or 0,
                "messages_by_status": counts,
                "archived": agg[1] or 0,
                "trashed": agg[2] or 0,
                "latest_alert_local": timeutil.fmt_local(db.parse_iso(agg[3])),
                "listings_in_alerts": agg[4] or 0,  # cards extracted, all alerts (a car in two alerts counts twice)
                "unique_listings": len(unique_ids),
                "duplicates": max(0, (agg[4] or 0) - len(unique_ids)),
                "parse_failures": counts.get("failed", 0),
                "saved_searches": conn.execute("SELECT count(DISTINCT subject_hash) FROM trademe_messages").fetchone()[0],
                "coverage": "partial",
                "coverage_note": (
                    "Only the cars Trade Me puts in the owner's saved-search alert e-mails (at most 10 per e-mail; "
                    "more saved searches give more cars). Not the full Trade Me inventory."
                ),
                "last_run_stats": audit.get("stats", {}),
                "last_cleanup": {
                    k: audit.get(k) for k in ("archived", "archive_failed", "trash_due", "trashed", "trash_mode", "note")
                },
                "last_cleanup_local": timeutil.fmt_local(db.parse_iso(audit.get("at"))),
                "last_poll_local": timeutil.fmt_local(db.parse_iso(poll.get("at"))),
                "last_poll_pending": poll.get("pending"),
                "last_poll_error": poll.get("error"),
                "poll_minutes": s.trademe_poll_minutes,
                "trash_after_days": 30,
            }
        rep = conn.execute(
            "SELECT report_date, status, note, updated_at FROM daily_reports ORDER BY report_date DESC LIMIT 1"
        ).fetchone()
        return {
            "generated_local": timeutil.fmt_local(now),
            "sources": out,
            "trademe_mail": tm,
            "outgoing_report": (
                {
                    "date": rep["report_date"],
                    "status": rep["status"],
                    "note": rep["note"],
                    "updated_local": timeutil.fmt_local(db.parse_iso(rep["updated_at"])),
                }
                if rep
                else None
            ),
        }

    @app.get("/api/v1/research/backlog")
    def research_backlog(dev: Device, conn: Conn, status: str = "open", limit: int = 100):
        rows = conn.execute(
            "SELECT make, model, year, grade, market, feature, reason, priority, listings_affected, status, updated_at "
            "FROM research_tasks WHERE status=? ORDER BY priority DESC, listings_affected DESC LIMIT ?",
            (status, max(1, min(limit, 500))),
        ).fetchall()
        return {
            "tasks": [dict(r) for r in rows],
            "note": "Research tasks are created automatically; resolving them needs authorised research (see VEHICLE_KNOWLEDGE_REPORT.md).",
        }

    @app.get("/api/v1/knowledge/summary")
    def knowledge_summary(dev: Device, conn: Conn):
        q = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
        by_state = {r[0]: r[1] for r in conn.execute("SELECT state, COUNT(*) FROM variant_equipment GROUP BY state")}
        matched = {
            r[0]: r[1] for r in conn.execute("SELECT confidence, COUNT(*) FROM listing_variant_matches GROUP BY confidence")
        }
        return {
            "sources": q("SELECT COUNT(*) FROM knowledge_sources"),
            "variants": q("SELECT COUNT(*) FROM vehicle_variants"),
            "equipment_facts_by_state": by_state,
            "listings_by_identification_confidence": matched,
            "open_research_tasks": q("SELECT COUNT(*) FROM research_tasks WHERE status='open'"),
        }

    # ---- v3.3.3: in-app update. acf-deploy stores the release APK in ACF_APK_DIR (latest.json + acf-vX.Y.Z.apk).
    # The phone gets a short-lived link (the browser cannot send the device token), opens it, and Android installs
    # the APK as an update (same signing key). The repository stays private; nothing is public without a link.
    APK_LINK_TTL_S = 600

    def _latest_apk() -> dict | None:
        try:
            meta = json.loads((s.apk_dir / "latest.json").read_text())
        except (OSError, ValueError):
            return None
        ver = str(meta.get("version", ""))
        f = s.apk_dir / f"acf-v{ver}.apk"
        if not re.fullmatch(r"\d+\.\d+\.\d+", ver) or not f.is_file():
            return None
        return {"version": ver, "bytes": f.stat().st_size, "sha256": meta.get("sha256"), "path": f}

    @app.get("/api/v1/app/latest")
    def app_latest(dev: Device):
        a = _latest_apk()
        if not a:
            return {"available": False, "server_version": __version__}
        return {
            "available": True,
            "version": a["version"],
            "bytes": a["bytes"],
            "sha256": a["sha256"],
            "server_version": __version__,
        }

    @app.post("/api/v1/app/download-link")
    def app_download_link(dev: Device, conn: Conn):
        a = _latest_apk()
        if not a:
            raise HTTPException(404, "no app update is available on the server")
        tok = secrets.token_urlsafe(32)
        with db.tx(conn):
            db.kv_set(
                conn,
                "apk_link",
                {
                    "h": hashlib.sha256(tok.encode()).hexdigest(),
                    "exp": time.time() + APK_LINK_TTL_S,
                    "version": a["version"],
                    "device": dev,
                },
            )
            db.event(conn, "app_update", f"device {dev}: download link for app {a['version']}")
        return {"path": f"/api/v1/app/apk/{tok}", "version": a["version"], "expires_in_s": APK_LINK_TTL_S}

    @app.get("/api/v1/app/apk/{tok}")
    def app_apk(tok: str, conn: Conn):
        link = db.kv_get(conn, "apk_link") or {}
        ok = (
            len(tok) < 100
            and link.get("exp", 0) > time.time()
            and secrets.compare_digest(link.get("h", ""), hashlib.sha256(tok.encode()).hexdigest())
        )
        a = _latest_apk() if ok else None
        if not a or a["version"] != link.get("version"):
            raise HTTPException(404, "link expired; tap Update in the app again")
        return FileResponse(
            a["path"],
            media_type="application/vnd.android.package-archive",
            filename=f"auckland-smart-car-finder-v{a['version']}.apk",
        )

    # ---- v3.3.2: owner-entered prices for Trade Me alert cars whose e-mail had no price ---------------------
    @app.get("/api/v1/trademe/missing-prices")
    def missing_prices_ep(dev: Device, conn: Conn):
        return {
            "listings": pipeline.missing_prices(conn, include_syn),
            "note": "The alert e-mail had no price. Open the link yourself, then type the price shown on Trade Me. "
            "The server never opens Trade Me pages; a price in a later alert replaces yours.",
        }

    @app.put("/api/v1/cars/{listing_id}/owner-price")
    def owner_price_ep(listing_id: int, body: OwnerPriceIn, dev: Device, conn: Conn):
        r = conn.execute("SELECT is_synthetic FROM vehicle_listings WHERE id=?", (listing_id,)).fetchone()
        if not r or (r[0] and not include_syn):
            raise HTTPException(404, "not found")
        row = pipeline.set_owner_price(conn, s, listing_id, body.price_nzd, dev, db.utcnow())
        if row is None:
            raise HTTPException(409, "only Trade Me alert cars without an advertised price take an owner price")
        cls = conn.execute("SELECT classification FROM vehicle_matching_results WHERE listing_id=?", (listing_id,)).fetchone()
        return {
            "id": listing_id,
            "price_nzd": row["price_nzd"],
            "price_source": row["price_source"],
            "classification": cls[0] if cls else None,
        }

    @app.get("/api/v1/imports")
    def imports_list(dev: Device, conn: Conn):
        return {
            "imports": imports.list_all(conn),
            "note": "Owner-submitted listings are kept separate and never appear in the active lists or the email.",
        }

    @app.post("/api/v1/imports", status_code=201)
    def imports_submit(body: ImportIn, dev: Device, conn: Conn):
        if not refresh_rl.allow(f"imp{dev}"):
            raise HTTPException(429, "too many imports; try again later")
        return imports.submit(conn, body.url, body.model_dump(exclude={"url"}, exclude_none=True), providers, s)

    @app.delete("/api/v1/imports/{import_id}")
    def imports_delete(import_id: int, dev: Device, conn: Conn):
        if not imports.delete(conn, import_id):
            raise HTTPException(404, "not found")
        return {"deleted": import_id}

    # ---- web version (owner 2026-12-07): the same Flutter app built for the browser, served at /acf/ ----------
    # (Caddy's /acf/* route strips the prefix). Mounted last, so every /api/v1 route above wins.
    if s.web_dir and (s.web_dir / "index.html").is_file():
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=s.web_dir, html=True), name="web")

    return app


def app_factory() -> FastAPI:
    return create_app()
