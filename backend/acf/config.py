"""Environment-driven settings. No secrets have defaults; nothing secret is ever logged."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


def _int(name: str, default: int) -> int:
    return int(_env(name, str(default)))  # type: ignore[arg-type]


def _float(name: str, default: float) -> float:
    return float(_env(name, str(default)))  # type: ignore[arg-type]


def _bool(name: str, default: bool) -> bool:
    return (_env(name, "1" if default else "0") or "").lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    db_path: Path = field(default_factory=lambda: Path(_env("ACF_DB_PATH", "/var/lib/auckland-smart-car-finder/acf.db")))  # type: ignore[arg-type]
    # web build (flutter build web) shipped in the release tarball next to backend/: <release>/web
    web_dir: Path | None = field(
        default_factory=lambda: Path(_env("ACF_WEB_DIR", str(Path(__file__).resolve().parents[2] / "web")))  # type: ignore[arg-type]
    )
    # web version without login (owner 2026-12-07): read/filter endpoints open to anyone with the address
    public_web: bool = field(default_factory=lambda: _bool("ACF_PUBLIC_WEB", True))
    apk_dir: Path = field(default_factory=lambda: Path(_env("ACF_APK_DIR", "/var/lib/auckland-smart-car-finder/app")))  # type: ignore[arg-type]
    backup_dir: Path = field(default_factory=lambda: Path(_env("ACF_BACKUP_DIR", "/var/lib/auckland-smart-car-finder/backups")))  # type: ignore[arg-type]
    timezone: str = "Pacific/Auckland"

    # Matching rules (owner requirements; env-overridable, documented in docs/MATCHING.md)
    min_year: int = field(default_factory=lambda: _int("ACF_MIN_YEAR", 2016))
    preferred_max_km: int = field(default_factory=lambda: _int("ACF_PREFERRED_MAX_KM", 100_000))
    # Mandatory regulated fees a dealer adds on top of price + ORC (e.g. Tyrewise stewardship fee).
    extra_fee_allowance_nzd: int = field(default_factory=lambda: _int("ACF_EXTRA_FEE_ALLOWANCE_NZD", 40))
    # Email report limits only; the app returns all currently verified qualifying matches.
    confirmed_shown: int = field(default_factory=lambda: max(1, min(50, _int("ACF_CONFIRMED_SHOWN", 5))))
    potential_shown: int = field(default_factory=lambda: max(0, min(50, _int("ACF_POTENTIAL_SHOWN", 10))))

    # Verification
    verify_max_age_hours: float = field(default_factory=lambda: _float("ACF_VERIFY_MAX_AGE_HOURS", 26.0))
    pre_send_verify_max_age_minutes: int = field(default_factory=lambda: _int("ACF_PRESEND_VERIFY_MAX_AGE_MIN", 60))
    # "Still tracking" app section: inconclusive checks stay visible this many days after the last verified-active check
    unverified_keep_days: int = field(default_factory=lambda: max(1, min(60, _int("ACF_UNVERIFIED_KEEP_DAYS", 7))))

    # Polite HTTP
    http_timeout_s: float = field(default_factory=lambda: _float("ACF_HTTP_TIMEOUT_S", 25.0))
    http_min_interval_s: float = field(default_factory=lambda: _float("ACF_HTTP_MIN_INTERVAL_S", 3.0))
    user_agent: str = field(
        default_factory=lambda: _env(
            "ACF_USER_AGENT", "AucklandSmartCarFinder/1.0 (personal non-commercial; low-rate; robots.txt compliant)"
        )
    )  # type: ignore[arg-type]
    max_detail_pages_per_run: int = field(default_factory=lambda: _int("ACF_MAX_DETAIL_PAGES", 400))
    # time per source and run for detail pages: a site with a 20 s Crawl-delay gets 60 pages a run (owner 2026-12-12)
    source_time_budget_s: int = field(default_factory=lambda: _int("ACF_SOURCE_TIME_BUDGET_S", 1200))
    # Sources (different websites) checked in parallel; each source keeps its own polite rate limit.
    max_parallel_sources: int = field(default_factory=lambda: max(1, min(4, _int("ACF_MAX_PARALLEL_SOURCES", 3))))
    # Automatic source finder (owner 2026-12-11): after the daily e-mail, check candidate Auckland dealer sites.
    source_finder_enabled: bool = field(default_factory=lambda: _bool("ACF_SOURCE_FINDER", True))
    source_finder_budget_s: int = field(default_factory=lambda: _int("ACF_SOURCE_FINDER_BUDGET_S", 900))
    source_finder_max_checks: int = field(default_factory=lambda: _int("ACF_SOURCE_FINDER_MAX_CHECKS", 10))

    # Scheduler
    min_lead_minutes: int = field(default_factory=lambda: _int("ACF_MIN_LEAD_MIN", 20))
    max_lead_minutes: int = field(default_factory=lambda: _int("ACF_MAX_LEAD_MIN", 120))
    catchup_hours: int = field(default_factory=lambda: _int("ACF_CATCHUP_HOURS", 12))
    worker_poll_s: float = field(default_factory=lambda: _float("ACF_WORKER_POLL_S", 15.0))

    # Email (sender account is configuration, recipients live in the DB)
    smtp_host: str = field(default_factory=lambda: _env("ACF_SMTP_HOST", "smtp.gmail.com"))  # type: ignore[arg-type]
    smtp_port: int = field(default_factory=lambda: _int("ACF_SMTP_PORT", 465))
    smtp_user: str | None = field(default_factory=lambda: _env("ACF_SMTP_USER"))
    smtp_password: str | None = field(default_factory=lambda: _env("ACF_SMTP_PASSWORD"), repr=False)
    smtp_from: str | None = field(default_factory=lambda: _env("ACF_SMTP_FROM"))
    email_max_attempts: int = field(default_factory=lambda: _int("ACF_EMAIL_MAX_ATTEMPTS", 3))
    # Owner rule (2026-12-01): no email at all unless at least one confirmed match exists
    email_only_when_confirmed: bool = field(default_factory=lambda: _bool("ACF_EMAIL_ONLY_CONFIRMED", True))

    # API
    refresh_rate_limit_per_hour: int = field(default_factory=lambda: _int("ACF_REFRESH_PER_HOUR", 6))
    enroll_code_ttl_minutes: int = field(default_factory=lambda: _int("ACF_ENROLL_TTL_MIN", 15))
    retention_days: int = field(default_factory=lambda: _int("ACF_RETENTION_DAYS", 180))
    providers_enabled: str = field(
        default_factory=lambda: _env(
            "ACF_PROVIDERS",
            "twocheapcars,hyundainz,andrewsimms,southernautos,easyauto123,ajmotors,infinitycars,pearcebrothers,nzcheapcars,bestdeal0800,autozone,thegarage,carsconnect,alexandermotors,luxxio,gvi,industrymotors,shoreprestige,planetcars,sharpcars,acmecars,djauto,trustmotors,mrmotors,lincolnroadcars,acev,aucklandpetrolheads,auracars,auto4u,autocentral,autocorner,autoglobe,autolegend,autosave,autostation,carplanet,carpoint,championmotors,cmknz,countiescommercial,croydons,devcars,dreamlinemotors,driveandsavecars,dtrmotors,frontlinecars,fusioncars,futuremotors,highbeamcars,ichinenautos,justqualitycars,mhm,merlionmotors,millcars,number1motors,oceaniccars,oracleautos,paragonmotors,philgoodmotors,precisionautos,sitharicars,supercheaprides,carwarehouse,takapunamotorgroup,uniquecarsltd,vdomotors,visionautos,wilkinsontrading,motorcom,motortraders,kaitiakicars,southaucklandmotors,andrewsimmsnissan,tristramauckland,aucklandminigarage,manukauautos,rogergillmotors,forthingauckland,fasstauto,janjapan,grandemotors,brocars,a2zcars,wheelsonline,gmcars,bestcars4u,motormates,esteemcars,13autos,utedirect,osakacarz,gcmotors,automaxcars,nzautohub,silverfernautos,motorbrothers",
        )
    )  # type: ignore[arg-type]
    # Trade Me saved-search alert e-mails (dedicated Gmail mailbox, IMAP, read-only). Password is a secret: acf.env only.
    trademe_imap_host: str = field(default_factory=lambda: _env("ACF_TRADEME_IMAP_HOST", "imap.gmail.com"))  # type: ignore[arg-type]
    trademe_imap_user: str | None = field(default_factory=lambda: _env("ACF_TRADEME_IMAP_USER"))
    trademe_imap_password: str | None = field(default_factory=lambda: _env("ACF_TRADEME_IMAP_PASSWORD"), repr=False)
    # mailbox housekeeping (v3.3.0): label CarFinder/Processed + archive after durable storage; 30-day trash mode
    trademe_archive: bool = field(default_factory=lambda: _bool("ACF_TRADEME_ARCHIVE", True))
    trademe_trash_mode: str = field(default_factory=lambda: (_env("ACF_TRADEME_TRASH_MODE", "on") or "on").lower())
    # idle-time catch-up re-check (owner 2026-12-22): every N minutes when the worker is free
    catchup_minutes: int = field(default_factory=lambda: _int("ACF_CATCHUP_MIN", 15))  # 0 = off
    catchup_age_h: float = field(default_factory=lambda: float(os.environ.get("ACF_CATCHUP_AGE_H", "18")))
    catchup_batch: int = field(default_factory=lambda: max(1, _int("ACF_CATCHUP_BATCH", 40)))
    catchup_per_source: int = field(default_factory=lambda: max(1, _int("ACF_CATCHUP_PER_SOURCE", 6)))
    trademe_poll_minutes: int = field(default_factory=lambda: max(5, _int("ACF_TRADEME_POLL_MIN", 20)))
    allow_fixture_provider: bool = field(default_factory=lambda: _bool("ACF_ALLOW_FIXTURE_PROVIDER", False))

    @property
    def email_configured(self) -> bool:
        return bool(self.smtp_user and self.smtp_password and self.smtp_from)


def get_settings() -> Settings:
    return Settings()
