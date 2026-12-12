"""Provider adapter contract. Each provider is a self-contained module; add new ones in registry.py."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from acf.http import PoliteClient


class PageOutcome(StrEnum):
    ACTIVE = "active"
    SOLD = "sold"
    EXPIRED = "expired"  # no longer advertised: 404/410, soft-404, redirect to search page
    WITHDRAWN = "withdrawn"
    TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"  # 5xx, 429, timeout, DNS — never proof of sale
    VERIFICATION_FAILED = "verification_failed"  # page exists but identity/details inconsistent
    UNKNOWN = "unknown"


@dataclass
class ListingRef:
    source_listing_id: str
    url: str
    hint_title: str = ""
    hint_year: int | None = None


@dataclass
class ParsedListing:
    source_listing_id: str
    url: str
    title: str
    make: str | None = None
    model: str | None = None
    variant: str | None = None
    year: int | None = None
    odometer_km: int | None = None
    fuel: str | None = None
    body: str | None = None
    transmission: str | None = None
    colour: str | None = None
    engine_cc: int | None = None  # engine size stated by the listing (cc); None = not stated
    nz_owners: int | None = None  # number of NZ owners stated by the listing; None = not stated
    price_nzd: int | None = None
    orc_nzd: int | None = None
    orc_included: bool | None = None
    location: str | None = None
    region: str | None = None
    dealer: str | None = None
    vin: str | None = None
    registration: str | None = None
    stock_number: str | None = None
    features: list[str] = field(default_factory=list)
    description: str = ""
    sold_flag: bool = False
    observed_at: datetime | None = None  # when the source itself stated the listing (e-mail alerts); None = fetched now


@dataclass
class PageResult:
    outcome: PageOutcome
    reason: str
    http_status: int | None
    final_url: str
    listing: ParsedListing | None = None


class Provider(ABC):
    id: str
    name: str
    base_url: str
    allowed_hosts: frozenset[str]
    integration: str
    permission_basis: str
    coverage_note: str
    synthetic: bool = False
    verifiable: bool = True  # False: listings cannot be re-checked at the source (e.g. e-mail alerts)

    @abstractmethod
    def discover(self, client: PoliteClient) -> list[ListingRef]:
        """Return candidate listing references (cheap, pre-filtered where the source permits)."""

    @abstractmethod
    def fetch(self, client: PoliteClient, ref: ListingRef) -> PageResult:
        """Fetch and classify one listing page (also used for revalidation)."""


@dataclass(frozen=True)
class UnavailableSource:
    """An investigated source that cannot be integrated legitimately (shown in the coverage report)."""

    id: str
    name: str
    base_url: str
    availability: str  # unavailable | requires_authorization | requires_payment
    reason: str
    evidence: str
