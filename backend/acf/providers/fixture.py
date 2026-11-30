"""SYNTHETIC fixture provider for local demos and tests. Gated by ACF_ALLOW_FIXTURE_PROVIDER."""

from __future__ import annotations

from acf.providers.twocheapcars import TwoCheapCars
from acf.synthetic import SYN_BASE, SYN_HOST, SyntheticSite, demo_cars


class FixtureProvider(TwoCheapCars):
    id = "fixture"
    name = "Synthetic Fixture Dealer"
    base_url = SYN_BASE
    host = SYN_HOST
    allowed_hosts = frozenset({SYN_HOST})
    integration = "synthetic (tests/demo only)"
    permission_basis = "synthetic data generated locally"
    coverage_note = "SYNTHETIC — never shown in production"
    synthetic = True

    def __init__(self, site: SyntheticSite | None = None, min_year: int = 2016):
        super().__init__(min_year=min_year)
        self.site = site or SyntheticSite(demo_cars())

    def transport(self):
        return self.site.transport()
