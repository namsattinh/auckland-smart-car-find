# Matching, equipment evidence and validation rules

## Classification (V2: three levels)
| Class | Rule | Shown |
|---|---|---|
| **confirmed** | Basics met (Auckland, 2016+, SUV/crossover); verified active within 26 h (app) or 60 min (email); drive-away price (price + mandatory ORC + fee allowance) known and within budget; touchscreen, ACC, BSM and AEB each **evidenced** with high confidence, either by the listing (CONFIRMED_PRESENT) or by exact-variant standard specification (INFERRED_FROM_STANDARD_SPECIFICATION) | app "Confirmed Matches", email "CONFIRMED MATCHES" |
| **potential** | Basics met; verified active; **advertised** price within budget; no confirmed mandatory failure; but at least one mandatory item still uncertain after research. Uncertain items: equipment UNKNOWN, only indirect evidence, or on-road costs unknown. The uncertainties are listed per car | app "Potential Matches" (with an uncertainty note), email "POTENTIAL MATCHES - NOT FULLY VERIFIED" |
| **rejected** | A confirmed mandatory failure: outside Auckland, older than 2016, over budget, not an SUV, mandatory equipment CONFIRMED_ABSENT, or sold/expired/withdrawn | never |
| unverified | A basic fact (location, year, body, price) could not be read | never |
| availability_unknown | Not verified active recently: temporarily unavailable, verification failed, or stale | never |

Missing advertisement text is **never** evidence of absence. Unknown equipment alone never rejects a car.

## Mandatory rules (all must pass)
1. The listing is `active` (see validation) and verified recently (`ACF_VERIFY_MAX_AGE_HOURS`, default 26).
2. The location region is Auckland. It is read from the listing page. Unknown → unverified.
3. The vehicle is an SUV or crossover. The dealer body field must contain SUV/crossover/4x4, or the model must be on the SUV model list (e.g. X-Trail 7-seat listed as "People Mover"). Hatch, sedan, van etc. → rejected.
4. Year ≥ `ACF_MIN_YEAR` (default 2016).
5. Budget, using the drive-away price:
   - drive-away price = advertised price + mandatory on-road costs (ORC);
   - the budget check also adds a regulated-fee allowance `ACF_EXTRA_FEE_ALLOWANCE_NZD` (default NZD 40, covering the Tyrewise tyre stewardship fee);
   - over the configured maximum → rejected;
   - ORC unknown → unverified;
   - for 2 Cheap Cars the published ORC (NZD 755) is re-read on every run.
6. Mandatory equipment, each with **high-confidence** evidence:
   - touchscreen infotainment;
   - Adaptive Cruise Control (ACC);
   - Blind Spot Monitoring (BSM);
   - Autonomous Emergency Braking (AEB).

## Equipment evidence (`backend/acf/equipment.py`)
Evidence sources, in order:
- **Listing feature list → listing title/description:** explicit, specific wording only, e.g.:
  - ACC: "adaptive cruise", "radar cruise", "ProPILOT", "MRCC", "ACC";
  - BSM: "blind spot", "BSM", "rear vehicle monitoring";
  - AEB: "autonomous/automatic emergency braking", "emergency brake", "pre-collision braking", "smart city brake support", "CMBS", "FCM";
  - touchscreen: "touch screen", "touch panel".
- **Vehicle Knowledge Database** (`backend/acf/data/vehicle_knowledge.json` → tables `knowledge_sources`, `vehicle_variants`, `variant_equipment`; module `knowledge.py`): standard equipment for an exact make/model/market (JDM ≠ NZ-new)/year range/grade pattern. Every non-UNKNOWN state must cite a source that was actually read (validated at load).
  - Variant states: STANDARD, OPTIONAL, NOT_AVAILABLE, UNKNOWN.
  - Individual-car states: CONFIRMED_PRESENT (listing), CONFIRMED_ABSENT (listing says not fitted, or NOT_AVAILABLE for a non-retrofittable feature), INFERRED_FROM_STANDARD_SPECIFICATION, UNKNOWN.
  - OPTIONAL equipment needs evidence about the individual car.
  - Grade-specific variants override generic ones. Conflicting facts at the same specificity become UNKNOWN.
  - "Originally fitted" does not prove the system still works; listing evidence of absence overrides the spec.

Current knowledge entries (all `market: JDM`, confidence high; full list in VEHICLE_KNOWLEDGE_REPORT.md):
- **Toyota C-HR 2016–2019:**
  - Toyota Safety Sense P on all grades, which gives ACC and AEB (Toyota releases of 14 Dec 2016 and 26 Nov 2014);
  - Blind Spot Monitor on G and G-T.
- **Mazda CX-5 KF:** from the Mazda release of 15 Dec 2016 (equipment table):
  - 2017 listings need "New Shape" in the title, to exclude the previous KE model;
  - Advanced SCBS (AEB) on all grades;
  - MRCC (ACC) and BSM on PROACTIVE and L Package.

Touchscreen is deliberately not recorded for either model, because the sources do not state touch operation.

Deliberate non-equivalences:
- "Cruise Control" ≠ ACC.
- "Parking sensors" and "reversing camera" ≠ BSM.
- "Forward collision warning" ≠ AEB.
- "Navigation", "Apple CarPlay" and "Bluetooth" ≠ touchscreen.

Package names are **medium** confidence (indirect) and cannot confirm a mandatory feature alone: "Honda Sensing", "EyeSight", "Toyota Safety Sense", "Pre-Collision System".

Negation is detected: "no blind spot monitor" → absent → rejected.

A KB "not standard" entry gives:
- **absent** for features that cannot be retrofitted (ACC, BSM, AEB);
- **unknown** for retrofittable ones (touchscreen, CarPlay, Android Auto, premium audio), because a dealer may have fitted an aftermarket head unit.

Short abbreviations are matched case-sensitively, so "acc." is not ACC.

Hyundai/Kia wording:
- "Forward Collision-Avoidance (Assist)" counts as AEB. Official Kia and Hyundai owner's manuals describe its "Emergency braking" stage.
- "Smart Cruise Control" counts as ACC.
- "Blind-Spot Collision-Avoidance/Warning" and "Blind-Spot View Monitor" count as BSM.
- "Lane Following Assist" and "Highway Driving Assist" count as lane centring.
- The bare abbreviation "FCA" is ignored: on multi-brand dealer pages it can mean Fiat Chrysler Automobiles.

Market (JDM / NZ-new):
- For a provider with a fixed market, that market is used (2 Cheap Cars = JDM).
- Otherwise the market comes only from explicit listing wording ("NZ New" or "Japanese import"). Conflicting wording leaves it unknown.

Optional features never cause rejection; they only raise the ranking: CarPlay, Android Auto, lane keep/departure, lane centring, 360° camera, HUD, premium audio, sunroof, electric/memory seats, leather.

## Research backlog
Each unresolved mandatory item of a potential match becomes a `research_tasks` row, keyed by make|model|year|grade|market|feature.
- Reasons: `no_variant_knowledge`, `feature_unknown`, `optional_needs_listing_evidence`, `conflict`.
- Priority: listings affected × 10, plus 40 if it is the only open item (plus 20 if one of two).
- Tasks marked done are never reopened automatically.
- Visible at `GET /api/v1/research/backlog`.

## Internal score (0–100, never shown in email)
Confirmed matches are sorted by score. Potential matches are sorted by number of open items first (fewest first), then by score.
| Component | Weight | Rule |
|---|---|---|
| Reliability / ownership (evidence only) | 25 | From the variant's cited `reliability/assessment` characteristic: good 0.8, average 0.5, concerns 0.2. **Without evidence every vehicle gets 0.5, regardless of brand or country of origin** (no Japanese/Korean/European tiers). |
| Powertrain | 15 | Hybrid/PHEV 1.0, Petrol 0.7, EV 0.6, Diesel 0.5 |
| Year | 15 | linear from min year to current year |
| Odometer | 15 | ≤ 100,000 km: 1.0 → 0.4 linearly; above: 0.4 → 0 by 200,000 km (allowed, ranked lower) |
| Price | 10 | 2 × share of budget left, capped at 1 |
| Optional features | 10 | confirmed optional features / 6, capped |
| Comfort / size class (estimate) | 10 | e.g. RX 1.0, Harrier 0.9, CX-5/CR-V 0.8, RAV4/Outlander 0.75, C-HR/Vezel 0.5 |

Comfort/size class is an estimate based on the vehicle's physical size class (the same basis for every brand). Sound insulation and motion sickness are not scored until cited evidence exists. Nothing here is a guarantee. Korean, Japanese and other SUVs are treated identically; tests (`test_no_brand_or_country_bias_without_evidence`) enforce this.

## Listing validation (provider `classify`)
| Observation | Outcome |
|---|---|
| HTTP 200, URL/canonical/stock code identify the expected vehicle, details complete | active |
| Page marks the vehicle sold | sold |
| "No longer available" / "withdrawn" text | withdrawn |
| HTTP 404/410, soft 404 ("Not Found" page with HTTP 200), redirect to a search page or dealer homepage | expired (no longer advertised) |
| HTTP 5xx/429, timeout, connection error | temporarily_unavailable — never treated as sold, but also not shown as verified |
| Redirect to another vehicle/unrelated page/other host, stock code or canonical mismatch, missing year/price/odometer/fuel/location | verification_failed |

Every check is stored (`listing_verifications`) with time, HTTP status, final URL, outcome and price changes. Price changes also create an `application_events` row. Online verification shows the listing was live **when checked**; it cannot guarantee that the dealer still physically has the car.

## Duplicates (`backend/acf/dedup.py`)
- Exact match: same VIN or same plate.
- Fuzzy match, only across different sources:
  - same make, model and year;
  - odometer within max(300 km, 0.5 %);
  - price within 10 %;
  - colours equal when both are known.
- The same dealer with different stock numbers is never merged.
- Representative listing: active first, then most recently verified, then cheapest drive-away price.
