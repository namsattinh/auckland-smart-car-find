"""Shared fixtures. All data here is SYNTHETIC."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from acf import db
from acf.config import Settings
from acf.providers.fixture import FixtureProvider
from acf.synthetic import SynCar, SyntheticSite


class Clock:
    def __init__(self, t: datetime):
        self.t = t

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **kw):
        from datetime import timedelta

        self.t = self.t + timedelta(**kw)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        db_path=tmp_path / "acf.db",
        backup_dir=tmp_path / "backups",
        providers_enabled="fixture",
        allow_fixture_provider=True,
        http_min_interval_s=0,
    )


@pytest.fixture
def conn(settings):
    c = db.connect(settings.db_path)
    db.migrate(c)
    yield c
    c.close()


def good_car(id="20001", **kw) -> SynCar:
    base = dict(
        year=2019,
        make="Toyota",
        model="RAV4",
        variant="Hybrid G",
        km=60000,
        fuel="Hybrid",
        price=27000,
        features=["Adaptive Cruise Control", "Blind Spot Monitor", "Touchscreen"],
        description="Autonomous emergency braking.",
    )
    base.update(kw)
    return SynCar(id, **base)


@pytest.fixture
def site():
    return SyntheticSite([good_car()])


@pytest.fixture
def provider(site):
    return FixtureProvider(site)


@pytest.fixture
def clock():
    return Clock(datetime(2026, 12, 1, 17, 0, tzinfo=UTC))  # 2026-12-02 06:00 NZDT
