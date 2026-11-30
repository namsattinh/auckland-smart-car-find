from acf import equipment as e


def ev(features=(), desc="", title="2019 X Y", **kw):
    return e.evaluate(
        title=title,
        features=list(features),
        description=desc,
        make=kw.get("make"),
        model=kw.get("model"),
        year=kw.get("year"),
        variant=kw.get("variant"),
        market=kw.get("market", "JDM"),
    )


def test_plain_cruise_control_is_not_adaptive():
    assert ev(["Cruise Control"])["adaptive_cruise"].status == "unknown"


def test_adaptive_cruise_terms():
    for t in ("Adaptive Cruise Control", "Radar Cruise Control", "Mazda Radar Cruise Control (MRCC)", "ProPILOT", "ACC"):
        r = ev([t])["adaptive_cruise"]
        assert r.status == "confirmed" and r.confidence == "high", t


def test_parking_sensors_are_not_blind_spot():
    r = ev(["Parking Sensors", "Reversing Camera"])
    assert r["blind_spot"].status == "unknown"


def test_blind_spot_terms():
    for t in ("Blind Spot Monitor", "BSM", "Rear Vehicle Monitoring", "Blind-spot warning"):
        assert ev([t])["blind_spot"].status == "confirmed", t


def test_collision_warning_is_not_aeb():
    assert ev(["Forward Collision Warning"])["aeb"].status == "unknown"


def test_aeb_terms_and_package_names():
    for t in ("Autonomous Emergency Braking", "Emergency Brake Package", "Smart City Brake Support", "AEB"):
        assert ev(title=f"2019 X {t}")["aeb"].confidence == "high", t
    assert ev(["EyeSight"])["aeb"].confidence == "medium"  # package name: indirect evidence only


def test_navigation_or_carplay_is_not_touchscreen():
    r = ev(["Navigation", "Apple CarPlay", "Bluetooth Audio"])
    assert r["touchscreen"].status == "unknown" and r["apple_carplay"].status == "confirmed"


def test_negation_marks_absent():
    r = ev(desc="Sorry, no blind spot monitor on this grade.")
    assert r["blind_spot"].status == "absent"


def test_case_sensitive_abbreviations():
    assert ev(desc="acc. to the dealer")["adaptive_cruise"].status == "unknown"


def test_mandatory_confirmed_requires_high_confidence():
    full = ev(["Touchscreen", "Adaptive Cruise", "Blind Spot Monitor", "Autonomous Emergency Braking"])
    assert e.mandatory_confirmed(full)[0]
    indirect = ev(["Touchscreen", "EyeSight", "Blind Spot Monitor"])
    ok, problems = e.mandatory_confirmed(indirect)
    assert not ok and any("indirect" in p for p in problems)


def test_hyundai_kia_terms():
    r = ev(
        desc="Smart Cruise Control with Stop & Go | Blind Spot Collision-Avoidance Assist | Lane Keep Assist & "
        "Forward Collision Avoidance | Dual 12.3'' Panoramic Displays (Digital Cluster + Touchscreen) | Lane Following Assist"
    )
    assert all(r[f].status == "confirmed" and r[f].confidence == "high" for f in e.MANDATORY)
    assert r["lane_centering"].status == "confirmed"
    assert ev(desc="Forward Collision Warning")["aeb"].status == "unknown"  # warning only is not AEB
    assert ev(desc="FCA dealer group vehicle")["aeb"].status == "unknown"  # ambiguous abbreviation not used
