"""easyauto123 (easyauto123.co.nz) - Eagers Automotive used-car stores: North Harbour (Wairau Valley) and Manukau in
Auckland, plus Christchurch (rejected as outside Auckland from each car's own yard address).

Same dealer-website platform (AutoPlay) as Andrew Simms: /stock?condition=Used list, /stock/details/{id}/{slug}-used
pages with schema.org JSON-LD `Car` (VIN, brand, model, trim, year, odometer, fuel, colour, price, availability),
plate, stock number, drive-away price wording and the yard address ("A: ...").

Permission basis (checked 2026-12-06, see PROVIDER_COVERAGE.md): robots.txt `User-agent: *` disallows only system paths
(/administrator/, /cache/, /tmp/ ...) and publishes a stock sitemap (/stock/sitemap). The website terms of use
(Eagers Automotive "Website Terms of Use", June 2024) contain no clause about automated access, copying or storing.
We read <= 1 page / 3 s, once a day (about 230 used cars).
"""

from __future__ import annotations

from acf.providers.andrewsimms import AndrewSimms

HOST = "easyauto123.co.nz"
BASE = f"https://{HOST}"


class EasyAuto123(AndrewSimms):
    id = "easyauto123"
    name = "easyauto123 (North Harbour & Manukau, Auckland)"
    base_url = BASE
    host = HOST
    allowed_hosts = frozenset({HOST})
    dealer_name = "easyauto123"
    permission_basis = (
        "robots.txt allows /stock and publishes a stock sitemap; Eagers Automotive website terms of use (June 2024) "
        "contain no clause against automated access (checked 2026-12-06)"
    )
    coverage_note = (
        "Used stock of easyauto123 (about 230 cars: Ford, Hyundai, Mitsubishi, Toyota, BYD and others). Auckland stores "
        "North Harbour and Manukau; Christchurch cars are rejected as outside Auckland. Drive-away prices; VIN and plate "
        "published."
    )
