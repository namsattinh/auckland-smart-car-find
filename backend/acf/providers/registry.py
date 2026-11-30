"""Provider registry and the investigated-but-unavailable source list (coverage report)."""

from __future__ import annotations

from acf.config import Settings
from acf.providers.base import Provider, UnavailableSource
from acf.providers.twocheapcars import TwoCheapCars

CHECKED = "2026-11-30"

UNAVAILABLE: list[UnavailableSource] = [
    UnavailableSource(
        "trademe",
        "Trade Me Motors",
        "https://www.trademe.co.nz/a/motors",
        "unavailable",
        "Official API is only for in-trade sellers; it explicitly does not support personal/non-commercial use, "
        "buyer-side tools, price monitoring or data aggregation. robots.txt disallows /a/*listing/ for crawlers.",
        f"developer.trademe.co.nz/api-overview/use-cases (read {CHECKED}); trademe.co.nz/robots.txt",
    ),
    UnavailableSource(
        "autotrader",
        "AutoTrader NZ",
        "https://autotrader.co.nz",
        "unavailable",
        "Terms allow content to be downloaded/viewed only 'using an industry-standard Web browser' for personal use; "
        "copying/republishing is prohibited. No public API found.",
        f"autotrader.co.nz/terms-and-conditions/ (read {CHECKED})",
    ),
    UnavailableSource(
        "turners",
        "Turners Cars",
        "https://www.turners.co.nz",
        "unavailable",
        "Website Terms 5.1(e): you may not 'use automated scripts to collect information from or otherwise interact "
        "with the Website'; 4.2 forbids storing content in a database. Turners e-mail alerts exist but storing their "
        "content is also restricted by 4.2 (owner legal decision required).",
        f"Turners Website Terms and Conditions May 2025 (PDF, read {CHECKED})",
    ),
    UnavailableSource(
        "driven",
        "Driven Car Guide (NZME)",
        "https://www.drivencarguide.co.nz",
        "unavailable",
        "NZME terms: may not 'form a database ... by systematically downloading or storing' material; access for "
        "software development purposes needs prior written consent.",
        f"drivencarguide.co.nz/terms-conditions (read {CHECKED})",
    ),
    UnavailableSource(
        "nzc",
        "NZC (nzc.co.nz)",
        "https://www.nzc.co.nz",
        "unavailable",
        "Site did not respond (upstream connection failure) during investigation; terms could not be reviewed.",
        f"connection attempts {CHECKED}",
    ),
    UnavailableSource(
        "aucklandcitytoyota",
        "Auckland City Toyota",
        "https://www.aucklandcitytoyota.co.nz",
        "unavailable",
        "Domain redirects to toyota.co.nz dealer pages; Toyota NZ terms and robots not yet reviewed (pending).",
        f"redirect observed {CHECKED}",
    ),
    UnavailableSource(
        "lexusofauckland",
        "Lexus of Auckland",
        "https://www.lexusofauckland.co.nz",
        "unavailable",
        "Site did not respond during investigation; terms could not be reviewed.",
        f"connection attempts {CHECKED}",
    ),
]


def build_providers(settings: Settings) -> list[Provider]:
    wanted = {p.strip() for p in settings.providers_enabled.split(",") if p.strip()}
    out: list[Provider] = []
    if "twocheapcars" in wanted:
        out.append(TwoCheapCars(min_year=settings.min_year))
    if "fixture" in wanted:
        if not settings.allow_fixture_provider:
            raise RuntimeError("fixture provider requested but ACF_ALLOW_FIXTURE_PROVIDER is not set")
        from acf.providers.fixture import FixtureProvider

        out.append(FixtureProvider())
    return out
