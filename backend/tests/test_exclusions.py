from acf import exclusions


def test_norm_and_match_ignore_case_spaces_and_punctuation():
    assert exclusions.norm("Toyota C-HR") == "toyotachr"
    pats = [exclusions.norm(n) for n in ["Mazda MX-30", "Mitsubishi Eclipse Cross", "Toyota C-HR"]]
    hit = lambda **r: exclusions.is_excluded(r, pats)  # noqa: E731
    assert hit(make="Mazda", model="MX-30", variant="E35 Hybrid", title=None)
    assert hit(make="MITSUBISHI", model="Eclipse Cross", variant="PHEV VRX", title="")
    assert hit(make=None, model=None, variant=None, title="2019 Toyota CHR Hybrid G")
    assert not hit(make="Toyota", model="RAV4", variant="Hybrid", title="2020 Toyota RAV4")
    assert not hit(make="Mitsubishi", model="Outlander", variant="PHEV", title="Mitsubishi Outlander")
    assert not hit(make="Mazda", model="CX-30", variant=None, title="Mazda CX-30")
