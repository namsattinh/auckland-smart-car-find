"""Provider registry and the investigated-but-unavailable source list (coverage report)."""

from __future__ import annotations

from acf.config import Settings
from acf.providers import motorcentral
from acf.providers.andrewsimms import AndrewSimms
from acf.providers.base import Provider, UnavailableSource
from acf.providers.easyauto123 import EasyAuto123
from acf.providers.hyundainz import HyundaiNZ
from acf.providers.southernautos import SouthernAutos
from acf.providers.twocheapcars import TwoCheapCars

CHECKED = "2026-11-30"

UNAVAILABLE: list[UnavailableSource] = [
    UnavailableSource(
        "armstrongs",
        "Armstrong's Motor Group (incl. Auckland City Toyota, Armstrong's Mazda/Nissan/Peugeot Auckland)",
        "https://www.armstrongs.co.nz/our-vehicles/",
        "unavailable",
        "Terms of use 2.5(d)-(e): no 'systematic or automated data collection activities (including without limitation "
        "scraping, data mining, data extraction and data harvesting) ... without our express written consent', and no "
        "access 'using any robot, spider or other automated means' (robots.txt itself allows crawling).",
        "armstrongs.co.nz/legals/terms-of-use/ (read 2026-12-01)",
    ),
    UnavailableSource(
        "mitsubishinz",
        "Mitsubishi Motors NZ (national)",
        "https://www.mmnz.co.nz",
        "unavailable",
        "No national used-vehicle listing found (/used-vehicles/ and /diamond-approved/ return 404); used Mitsubishis "
        "are listed by individual dealers.",
        "mmnz.co.nz (checked 2026-12-01)",
    ),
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
        "Domain redirects to toyota.co.nz dealer pages, whose terms prohibit robots/scrapers (see toyotanz).",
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
    UnavailableSource(
        "toyotanz",
        "Toyota NZ used vehicles (incl. Auckland Toyota dealers, East & South Toyota)",
        "https://www.toyota.co.nz/used-vehicles/",
        "unavailable",
        "Legal terms: you agree not to 'use a harvesting bot, robot, spider, scraper, or other unauthorised automated means "
        "to access this website'. Written permission from Toyota NZ would be required.",
        f"toyota.co.nz/legal-and-privacy-policy/ (read {CHECKED})",
    ),
    UnavailableSource(
        "lexusnz",
        "Lexus NZ pre-owned",
        "https://www.lexus.co.nz/en/lexus-pre-owned/listing.html",
        "unavailable",
        "Same Toyota NZ legal terms prohibit robots/scrapers; robots.txt content signal 'use=reference'.",
        f"lexus.co.nz/en/miscellaneous/legal-privacy.html (read {CHECKED})",
    ),
    UnavailableSource(
        "hondanz",
        "Honda NZ",
        "https://www.honda.co.nz",
        "unavailable",
        "Site returns HTTP 403 to automated clients (bot protection). Not bypassed by design.",
        f"HTTP 403 observed {CHECKED}",
    ),
    UnavailableSource(
        "giltrap",
        "Giltrap group (incl. Kia North Shore, giltrapkia.co.nz -> kia.co.nz)",
        "https://www.giltrap.com",
        "unavailable",
        "Terms of use: you must not 'use any data gathering and extraction tools or software to extract information from the "
        "Internet Sites'. Written permission required.",
        f"giltrap.com/terms-of-use (read {CHECKED})",
    ),
    UnavailableSource(
        "ingham",
        "Ingham Driven (incl. Ingham North Shore and Auckland Kia/Hyundai branches)",
        "https://www.inghamdriven.nz",
        "unavailable",
        "Terms: 'No other use, including reproducing, adapting, distributing, storing ... any material appearing on this Site "
        "is allowed without our written permission.'",
        f"inghamdriven.nz/terms-and-conditions/1/549/ (read {CHECKED})",
    ),
    UnavailableSource(
        "ebbett",
        "Ebbett group (incl. Pukekohe Kia/Hyundai)",
        "https://www.ebbett.co.nz",
        "unavailable",
        "Terms: content 'should not be changed, copied, reproduced, sold, rented, used ... in any other way without the prior "
        "written permission of the Ebbett Group'.",
        f"ebbett.co.nz/terms-and-conditions (read {CHECKED})",
    ),
    UnavailableSource(
        "kianz",
        "Kia NZ (national)",
        "https://www.kia.co.nz",
        "unavailable",
        "No national used-car listing exists (/used-cars/ redirects to the home page); used Kias are listed by individual "
        "dealers (Andrew Simms Auckland Central Kia is integrated; Giltrap/Ingham/Ebbett prohibit automation).",
        f"kia.co.nz (checked {CHECKED})",
    ),
    UnavailableSource(
        "genesisnz",
        "Genesis NZ",
        "https://www.genesis.com",
        "unavailable",
        "No reachable NZ used-vehicle listing found (genesis.com/nz/en returned 404; genesis.co.nz did not resolve).",
        f"connection attempts {CHECKED}",
    ),
    UnavailableSource(
        "onlycars",
        "OnlyCars NZ (onlycars.co.nz marketplace)",
        "https://www.onlycars.co.nz",
        "unavailable",
        "Terms and conditions: you must not 'use any robot, spider or other automatic device, process or means to access "
        "the Site for any purpose, including monitoring or copying any of the material on the Site' without prior written "
        "consent; robots.txt also disallows ClaudeBot.",
        "onlycars.co.nz/terms-and-conditions and robots.txt (read 2026-12-10, owner request)",
    ),
    UnavailableSource(
        "winger",
        "Winger Motors (Auckland dealer group)",
        "https://winger.co.nz",
        "unavailable",
        "Every page, including robots.txt-allowed vehicle pages and the sitemap, answers automated clients with a "
        "Cloudflare bot challenge (HTTP 403, cf-mitigated: challenge); bot protection is never bypassed. Winger cars "
        "advertised on Trade Me can arrive through the owner's Trade Me saved-search alerts.",
        "winger.co.nz home page and sitemap_index.xml (checked 2026-12-10, owner request)",
    ),
]


LEGACY_DEFAULT_PROVIDERS = frozenset({"twocheapcars", "hyundainz", "andrewsimms"})
NEW_DEFAULT_PROVIDERS = frozenset({"southernautos", "easyauto123"} | motorcentral.DEALER_IDS)  # added 2026-12-03/06


def build_providers(settings: Settings) -> list[Provider]:
    wanted = {p.strip() for p in settings.providers_enabled.split(",") if p.strip()}
    if LEGACY_DEFAULT_PROVIDERS <= wanted:
        # the VM env file still lists the v2 default set: providers added to the default later are enabled too
        # (remove one explicitly with "-name" in ACF_PROVIDERS)
        wanted |= NEW_DEFAULT_PROVIDERS
    wanted -= {p[1:] for p in wanted if p.startswith("-")}
    out: list[Provider] = []
    if "twocheapcars" in wanted:
        out.append(TwoCheapCars(min_year=settings.min_year))
    if "andrewsimms" in wanted:
        out.append(AndrewSimms(min_year=settings.min_year))
    if "hyundainz" in wanted:
        out.append(HyundaiNZ(min_year=settings.min_year))
    if "southernautos" in wanted:
        out.append(SouthernAutos(min_year=settings.min_year))
    if "easyauto123" in wanted:
        out.append(EasyAuto123(min_year=settings.min_year))
    out.extend(motorcentral.build(wanted, settings.min_year))
    if settings.trademe_imap_user and settings.trademe_imap_password:
        from acf.providers.trademe_email import TradeMeEmail

        out.append(
            TradeMeEmail(
                settings.trademe_imap_host,
                settings.trademe_imap_user,
                settings.trademe_imap_password,
                archive=settings.trademe_archive,
                trash_mode=settings.trademe_trash_mode,
            )
        )
    if "fixture" in wanted:
        if not settings.allow_fixture_provider:
            raise RuntimeError("fixture provider requested but ACF_ALLOW_FIXTURE_PROVIDER is not set")
        from acf.providers.fixture import FixtureProvider

        out.append(FixtureProvider())
    return out
