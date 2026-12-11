"""Price vs the market (owner request 2026-12-11). SYNTHETIC listings only."""

from acf import market

N = 0


def add(conn, price, year=2019, km=60000, make="Toyota", model="Aqua", fuel="Hybrid", status="active", vehicle=None):
    global N
    N += 1
    cur = conn.execute(
        "INSERT INTO vehicle_listings(source_id, source_listing_id, url, title, make, model, fuel, year, odometer_km, "
        "price_nzd, status, vehicle_id, first_seen_at, last_seen_at) VALUES ('src',?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (str(N), f"https://x.example/{N}", "t", make, model, fuel, year, km, price, status, vehicle, "2026-12-01", "2026-12-01"),
    )
    return cur.lastrowid


def setup(conn):
    conn.execute(
        "INSERT INTO listing_sources(id, name, base_url, integration, availability, permission_basis) "
        "VALUES ('src','S','https://x.example','t','available','synthetic')"
    )
    for v in (1, 2):
        conn.execute("INSERT INTO vehicles(id, fingerprint, created_at) VALUES (?, ?, '2026-12-01')", (v, f"fp{v}"))


def test_percent_against_median_of_similar_cars(conn):
    setup(conn)
    me = add(conn, 18000)
    for p in (19000, 20000, 21000):
        add(conn, p, year=2020, km=80000)
    add(conn, 5000, year=2015)  # too old: not similar
    add(conn, 5000, km=95000)  # too many km: not similar
    add(conn, 5000, fuel="Petrol")  # other fuel: not similar
    add(conn, 5000, status="sold")  # no longer advertised
    ref = market.reference(conn)
    assert ref[me] == {"market_pct": -10, "market_median_nzd": 20000, "market_count": 3}


def test_too_few_similar_cars_or_duplicates_give_none(conn):
    setup(conn)
    me = add(conn, 18000, vehicle=1)
    add(conn, 20000, vehicle=1)  # the same car on another site is not a comparable
    add(conn, 20000, vehicle=2)
    add(conn, 21000, vehicle=2)  # one physical car counted once
    add(conn, 22000)
    assert market.note(market.reference(conn), me) == {"market_pct": None, "market_median_nzd": None, "market_count": 0}
    add(conn, 23000)
    assert market.reference(conn)[me]["market_count"] == 3


def test_make_model_case_and_punctuation_insensitive(conn):
    setup(conn)
    me = add(conn, 33000, make="Toyota", model="C-HR")
    for p in (30000, 30000, 30000):
        add(conn, p, make="TOYOTA", model="CHR", fuel="Petrol Hybrid")
    assert market.reference(conn)[me]["market_pct"] == 10


def test_only_requested_ids_are_computed_with_the_same_result(conn):
    setup(conn)
    me = add(conn, 18000)
    others = [add(conn, p, year=2020, km=80000) for p in (19000, 20000, 21000)]
    full = market.reference(conn)
    part = market.reference(conn, ids=[me])
    assert part == {me: full[me]}
    assert set(full) >= {me, *others}
    assert market.reference(conn, ids=[]) == {}
