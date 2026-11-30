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
