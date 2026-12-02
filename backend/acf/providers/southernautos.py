"""Southern Autos (southernautos.co.nz) - Suzuki/JAC dealer with multi-brand used stock, Botany (Golflands), Auckland.

Same dealer-website platform (AutoPlay) as Andrew Simms: /stock?condition=Used list, /stock/details/{id}/{slug}-used
pages with schema.org JSON-LD `Car` (VIN, brand, model, trim, year, odometer, fuel, colour, seats, price,
availability), plate, stock number, "Driveaway" price wording and dealer comments with a feature list.

Permission basis (checked 2026-12-03, see PROVIDER_COVERAGE.md): robots.txt `User-agent: *` disallows only
/wp-admin/ and publishes a stock sitemap (/stock/sitemap); the site publishes no website terms of use (only a privacy
policy and a "General statement on access to information"); no clause prohibiting automated access was found.
We read <= 1 page / 3 s, once a day (about 25 used cars).
"""

from __future__ import annotations

from acf.providers.andrewsimms import AndrewSimms

HOST = "southernautos.co.nz"
BASE = f"https://{HOST}"


class SouthernAutos(AndrewSimms):
    id = "southernautos"
    name = "Southern Autos (Botany, Auckland)"
    base_url = BASE
    host = HOST
    allowed_hosts = frozenset({HOST})
    dealer_name = "Southern Autos"
    permission_basis = (
        "robots.txt allows /stock and publishes a stock sitemap; no website terms of use prohibiting automated access "
        "published (only a privacy policy) (checked 2026-12-03)"
    )
    coverage_note = (
        "Used stock of Southern Autos, Botany, Auckland (about 25 cars, mostly Suzuki plus traded-in Mitsubishi, Hyundai, "
        "Subaru, Mazda, Toyota and others). Drive-away prices; VIN and plate published; dealer comments list features."
    )
