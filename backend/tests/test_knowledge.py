"""Vehicle Knowledge Database: variant identification, equipment states, evidence rules (synthetic knowledge)."""

import copy

import pytest

from acf import db, equipment, knowledge

SRC = {
    "s1": {
        "url": "https://example.invalid/brochure",
        "title": "Synthetic brochure",
        "type": "manufacturer",
        "retrieved": "2026-11-30",
    }
}
DATA = {
    "sources": SRC,
    "variants": [
        {
            "id": "x-all",
            "make": "Toyota",
            "model": "C-HR",
            "market": "JDM",
            "year_from": 2016,
            "year_to": 2019,
            "match_regex": None,
            "equipment": {
                "aeb": {"state": "STANDARD", "source": "s1", "evidence": "PCS standard", "confidence": "high"},
                "adaptive_cruise": {"state": "STANDARD", "source": "s1", "evidence": "radar cruise std", "confidence": "high"},
                "blind_spot": {"state": "OPTIONAL", "source": "s1", "evidence": "BSM option", "confidence": "high"},
                "touchscreen": {"state": "NOT_AVAILABLE", "source": "s1", "evidence": "no factory audio", "confidence": "high"},
            },
        },
        {
            "id": "x-g",
            "make": "Toyota",
            "model": "C-HR",
            "market": "JDM",
            "year_from": 2016,
            "year_to": 2019,
            "match_regex": r"(^|\s)G(\s|$)",
            "equipment": {"blind_spot": {"state": "STANDARD", "source": "s1", "evidence": "BSM std on G", "confidence": "high"}},
        },
        {
            "id": "nz-new",
            "make": "Toyota",
            "model": "C-HR",
            "market": "NZ-new",
            "year_from": 2017,
            "year_to": 2019,
            "match_regex": None,
            "equipment": {"touchscreen": {"state": "STANDARD", "source": "s1", "evidence": "8in touch", "confidence": "high"}},
        },
        {
            "id": "m-1",
            "make": "Mazda",
            "model": "CX-5",
            "market": "JDM",
            "year_from": 2018,
            "year_to": 2020,
            "match_regex": "a",
            "equipment": {"blind_spot": {"state": "STANDARD", "source": "s1", "evidence": "std", "confidence": "high"}},
        },
        {
            "id": "m-2",
            "make": "Mazda",
            "model": "CX-5",
            "market": "JDM",
            "year_from": 2018,
            "year_to": 2020,
            "match_regex": "b",
            "equipment": {
                "blind_spot": {"state": "NOT_AVAILABLE", "source": "s1", "evidence": "n/a", "confidence": "high"},
                "adaptive_cruise": {"state": "NOT_AVAILABLE", "source": "s1", "evidence": "no MRCC", "confidence": "high"},
            },
        },
    ],
}


def ev(make="Toyota", model="C-HR", year=2017, variant="Hybrid G", market="JDM", features=(), desc=""):
    return equipment.evaluate_full(
        title=f"{year} {make} {model} {variant}",
        features=list(features),
        description=desc,
        make=make,
        model=model,
        year=year,
        variant=variant,
        market=market,
        data=DATA,
    )


def test_standard_equipment_inferred_without_ad_mentions():
    evs, vm, _ = ev()
    assert evs["aeb"].state == equipment.INFERRED and evs["aeb"].status == "confirmed"
    assert evs["adaptive_cruise"].variant_id == "x-all" and vm.confidence == "high"


def test_specific_grade_overrides_generic_optional():
    evs, _, _ = ev(variant="Hybrid G")
    assert evs["blind_spot"].state == equipment.INFERRED and evs["blind_spot"].variant_id == "x-g"
    s_grade, _, _ = ev(variant="Hybrid S")
    assert s_grade["blind_spot"].state == equipment.UNKNOWN and "optional" in s_grade["blind_spot"].evidence


def test_optional_confirmed_by_listing_evidence():
    evs, _, _ = ev(variant="Hybrid S", features=["Blind Spot Monitor"])
    assert evs["blind_spot"].state == equipment.PRESENT


def test_retrofittable_not_available_is_unknown_not_absent():
    evs, _, _ = ev()
    assert evs["touchscreen"].state == equipment.UNKNOWN
    evs2, _, _ = ev(features=["Touch Screen"])  # dealer-fitted unit stated in the ad
    assert evs2["touchscreen"].state == equipment.PRESENT


def test_non_retrofittable_not_available_is_confirmed_absent():
    evs, _, _ = ev(make="Mazda", model="CX-5", year=2019, variant="b")
    assert evs["adaptive_cruise"].state == equipment.ABSENT and evs["adaptive_cruise"].status == "absent"


def test_conflicting_same_specificity_becomes_unknown():
    evs, vm, facts = ev(make="Mazda", model="CX-5", year=2019, variant="ab")
    assert facts["blind_spot"].state == "UNKNOWN" and "conflicting" in facts["blind_spot"].evidence
    assert evs["blind_spot"].state == equipment.UNKNOWN


def test_markets_are_never_equated():
    jdm, _, _ = ev(market="JDM")
    nz, vm, _ = ev(market="NZ-new")
    assert jdm["touchscreen"].state == equipment.UNKNOWN and nz["touchscreen"].state == equipment.INFERRED
    assert [v["id"] for v in vm.variants] == ["nz-new"]


def test_year_range_and_missing_identification():
    _, vm, _ = ev(year=2020)
    assert vm.variants == [] and vm.confidence == "none"
    _, vm2, _ = ev(year=None)
    assert vm2.confidence == "none"


def test_missing_ad_information_is_not_absence():
    evs, _, _ = ev(make="Honda", model="Vezel", year=2017, variant="Hybrid X")
    assert all(evs[f].state == equipment.UNKNOWN for f in equipment.MANDATORY)


def test_listing_negation_beats_standard_spec():
    evs, _, _ = ev(desc="Note: no autonomous emergency braking on this car")
    assert evs["aeb"].state == equipment.ABSENT


@pytest.mark.parametrize(
    "mutate,msg",
    [
        (lambda d: d["sources"]["s1"].update(url="http://insecure"), "https"),
        (lambda d: d["variants"][0]["equipment"]["aeb"].update(source="missing"), "cite"),
        (lambda d: d["variants"][0]["equipment"]["aeb"].update(state="YES"), "bad state"),
        (lambda d: d["variants"][0]["equipment"]["aeb"].update(evidence=""), "evidence"),
        (lambda d: d["variants"].append(copy.deepcopy(d["variants"][0])), "duplicate"),
    ],
)
def test_validation_rejects_uncited_or_malformed_knowledge(mutate, msg):
    d = copy.deepcopy(DATA)
    mutate(d)
    with pytest.raises(knowledge.KnowledgeError, match=msg):
        knowledge.validate(d)


def test_shipped_knowledge_is_valid_and_cited():
    data = knowledge.load()
    assert data["variants"] and all(s["url"].startswith("https://") for s in data["sources"].values())


def test_sync_to_db_and_research_tasks(conn):
    out = knowledge.sync_to_db(conn, DATA)
    assert out == {"sources": 1, "variants": 5}
    assert (
        conn.execute("SELECT state FROM variant_equipment WHERE variant_id='x-g' AND feature='blind_spot'").fetchone()[0]
        == "STANDARD"
    )
    knowledge.sync_to_db(conn, DATA)  # idempotent
    assert conn.execute("SELECT COUNT(*) FROM vehicle_variants").fetchone()[0] == 5
    k = knowledge.task_key("Honda", "Vezel", 2017, "Hybrid X", "JDM", "touchscreen")
    t = {
        k: {
            "make": "Honda",
            "model": "Vezel",
            "year": 2017,
            "grade": "Hybrid X",
            "market": "JDM",
            "feature": "touchscreen",
            "reason": "no_variant_knowledge",
            "priority": 50,
            "listings": 2,
        }
    }
    knowledge.upsert_research_tasks(conn, t)
    knowledge.upsert_research_tasks(conn, t)
    r = conn.execute("SELECT COUNT(*), MAX(listings_affected), MAX(status) FROM research_tasks").fetchone()
    assert tuple(r) == (1, 2, "open")
    conn.execute("UPDATE research_tasks SET status='done'")
    knowledge.upsert_research_tasks(conn, t)
    assert conn.execute("SELECT status FROM research_tasks").fetchone()[0] == "done"  # never silently reopened
    assert db.schema_version(conn) >= 2


def _states(make, model, year, grade, market="NZ-new"):
    from acf import knowledge

    vm = knowledge.match(make, model, year, grade, market)
    return {f: x.state for f, x in knowledge.equipment(vm).items()}


def test_korean_trim_patterns_distinguish_lx_lxplus_and_gt_line_plus():
    lx = _states("Kia", "Seltos", 2021, "LX 2.0P 6A 5Dr Hatch")
    assert lx["adaptive_cruise"] == lx["blind_spot"] == "NOT_AVAILABLE"
    assert lx["touchscreen"] == lx["aeb"] == "STANDARD"
    ltd = _states("Kia", "Seltos", 2020, "LTD IV 2.0P")
    assert all(ltd[f] == "STANDARD" for f in ("touchscreen", "adaptive_cruise", "blind_spot", "aeb"))
    assert _states("Kia", "Seltos", 2021, "LX+ 2.0P")["adaptive_cruise"] == "STANDARD"
    # Sportage 2WD LX Plus ('Urban' = 2WD) has plain cruise; AWD LX Plus has smart cruise
    assert _states("Kia", "Sportage", 2021, "Urban LX+ 2.0P 2WD")["adaptive_cruise"] == "NOT_AVAILABLE"
    assert _states("Kia", "Sportage", 2021, "LX Plus 2.0D AWD")["adaptive_cruise"] == "STANDARD"
    # Stonic 2021: GT Line has no BCA, GT Line+ has
    assert _states("Kia", "Stonic", 2021, "GT-LINE 1.0PT")["blind_spot"] == "NOT_AVAILABLE"
    plus = _states("Kia", "Stonic", 2021, "GT-LINE+ 1.0PT")
    assert all(plus[f] == "STANDARD" for f in ("touchscreen", "adaptive_cruise", "blind_spot", "aeb"))
    # Stonic MY22 LX-T is not LX Plus
    assert _states("Kia", "Stonic", 2022, "LX-T 1.0PT")["blind_spot"] == "NOT_AVAILABLE"


def test_korean_knowledge_respects_market_and_year_windows():
    # NZ-new brochures never apply to unknown-market or out-of-range cars
    assert _states("Kia", "Seltos", 2021, "LX 2.0P", market="unknown") == {}
    assert _states("Hyundai", "Tucson", 2019, "2.0 MPi 2WD", market="JDM") == {}
    assert "aeb" not in _states("Kia", "Sportage", 2018, "Urban LX 2.0P")  # 2018 builds straddle the May-2018 change
    tl = _states("Hyundai", "Tucson", 2019, "2.0 MPi 2WD A6 PE")
    assert tl["aeb"] == tl["adaptive_cruise"] == "NOT_AVAILABLE"
    lim = _states("Hyundai", "Tucson", 2019, "1.6T GDI LIMITED")
    assert all(lim[f] == "STANDARD" for f in ("touchscreen", "adaptive_cruise", "blind_spot", "aeb"))
    # Niro 'HEV Light' without 'Plus' may be the all-new SG2 -> no inference
    assert _states("Kia", "Niro", 2023, "HEV Light 1.6PH 6A") == {}
    assert _states("Kia", "Niro", 2023, "Plus HEV Light")["touchscreen"] == "STANDARD"


def test_powertrain_ignores_dealer_boilerplate_and_trusts_fuel_unless_title_names_a_hybrid():
    from acf import knowledge

    def c(make, model, title, fuel):
        return knowledge.classify_powertrain(make, model, 2020, title, fuel)[0]

    assert c("Mitsubishi", "ASX", "VRX 2.0P 2WD CVT", "Petrol") == "NOT_HYBRID"
    assert c("Jeep", "Grand Cherokee", "Summit 4xe 2.0T 8A PHEV", "Petrol") == "PHEV"  # title beats a wrong fuel field
    assert c("Jeep", "Grand Cherokee", "Summit 4xe 2.0T 8A", "Petrol") == "HYBRID_UNVERIFIED"  # never wrongly rejected
    assert c("Toyota", "Harrier", "Hybrid Premium", "Hybrid") == "FULL_HEV"
    assert c("Lexus", "NX", "NX300h Version L", "Hybrid") == "FULL_HEV"
    assert c("Suzuki", "Escudo", "1.4T Hybrid", "Hybrid") == "MHEV"
    assert c("Nissan", "Kicks", "X e-POWER", "Hybrid") == "FULL_HEV"
    assert c("Subaru", "XV", "Advance e-BOXER", None) == "HYBRID_UNVERIFIED"  # mild vs full not evidenced
    assert c("Kia", "Sorento", "2.2D", "Diesel") == "NOT_HYBRID"
    assert c("Tesla", "Model Y", "Long Range", "Electric") == "NOT_HYBRID"  # BEV is not accepted


def test_size_rule_uses_sourced_dimensions_against_the_evoque():
    from acf import knowledge

    assert knowledge.size_vs_reference(knowledge.dimensions("Toyota", "Harrier", 2018, "Hybrid"))[0] == "pass"
    assert knowledge.size_vs_reference(knowledge.dimensions("Toyota", "C-HR", 2018, "Hybrid G"))[0] == "fail"  # 2640 < 2660
    assert knowledge.size_vs_reference(knowledge.dimensions("Kia", "Stonic", 2022, "GT Line"))[0] == "fail"
    assert knowledge.size_vs_reference(knowledge.dimensions("Kia", "Niro", 2019, "Ltd HEV"))[0] == "pass"  # 4355 = reference
    assert knowledge.size_vs_reference(knowledge.dimensions("Ford", "Escape", 2020, "Hybrid"))[0] == "unknown"
    ref = knowledge.reference_vehicle()
    assert (ref["length_mm"], ref["wheelbase_mm"]) == (4355, 2660)


def test_gwm_haval_h6_hev_is_a_cited_full_hybrid():
    from acf.knowledge import classify_powertrain

    for make, model in (("GWM", "HAVAL H6"), ("Haval", "H6")):
        cls, _note, src = classify_powertrain(make, model, 2025, "2025 Haval H6 Facelift Ultra HEV 1.5P 4X2", "Hybrid")
        assert cls == "FULL_HEV" and src == "gwm-nz-haval-h6-powertrains"
    assert classify_powertrain("GWM", "HAVAL H6", 2025, "Ultra PHEV AWD", "PHEV")[0] == "PHEV"
    assert classify_powertrain("GWM", "Tank 300", 2026, "Lux 2.4D", "Diesel")[0] == "NOT_HYBRID"


def test_sourced_fielder_renegade_and_haval_h6_dimensions_and_trim_evidence():
    data = knowledge.load()
    fielder = knowledge.dimensions("Toyota", "Corolla Fielder", 2021, None, data)
    assert (fielder["length_mm"], fielder["wheelbase_mm"]) == (4400, 2600)
    assert knowledge.size_vs_reference(fielder, data)[0] == "fail"

    renegade = knowledge.dimensions("Jeep", "Renegade", 2023, "4xe", data)
    assert (renegade["length_mm"], renegade["wheelbase_mm"]) == (4249, 2570)
    assert knowledge.size_vs_reference(renegade, data)[0] == "fail"

    h6 = knowledge.dimensions("GWM", "H6", 2023, "Lux Hybrid", data)
    assert (h6["length_mm"], h6["wheelbase_mm"]) == (4653, 2738)
    assert knowledge.size_vs_reference(h6, data)[0] == "pass"

    lux = knowledge.equipment(knowledge.match("GWM", "H6", 2023, "Lux Hybrid", "NZ-new", data), data)
    assert all(lux[f].state == "STANDARD" for f in ("touchscreen", "adaptive_cruise", "blind_spot", "aeb"))
    ultra = knowledge.equipment(knowledge.match("GWM", "H6", 2023, "Ultra Hybrid", "NZ-new", data), data)
    assert all(ultra[f].state == "STANDARD" for f in ("touchscreen", "adaptive_cruise", "aeb"))
    assert ultra["blind_spot"].state == "UNKNOWN"


def test_model_code_specs_fill_engine_size_and_seats_only_for_the_same_powertrain():
    """Owner 2026-12-07: what the advert does not state is looked up in sourced model-code facts and stored."""
    from acf import knowledge as k

    chr_ = k.specs("Toyota", "C-HR", 2017, "HYBRID", "FULL_HEV")
    assert chr_["engine_cc"][0] == 1797 and chr_["seats"][0] == 5 and chr_["engine_cc"][1] == "toyota-jp-chr-zyx10-201805"
    assert k.specs("Toyota", "C-HR", 2017, "S-T", "NOT_HYBRID") == {}  # the 1.2 turbo petrol is not the hybrid
    assert k.specs("Toyota", "Corolla", 2019, "Fielder Hybrid", "FULL_HEV")["engine_cc"][0] == 1496
    assert k.specs("Toyota", "Corolla", 2019, "Touring Hybrid", "FULL_HEV") == {}  # other body/generation: not guessed
    assert k.specs("Toyota", "C-HR", 2021, "HYBRID", "FULL_HEV") == {}  # outside the sourced years
