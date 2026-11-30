# Matching, equipment evidence and validation rules

## Classification
| Class | Meaning | Shown in app / email |
|---|---|---|
| confirmed | Every mandatory rule is met **with evidence**; the listing was verified active within 26 h (app) or within 60 min (email) | yes |
| unverified | Nothing definitely fails, but something mandatory is unknown | no |
| rejected | A mandatory rule definitely fails | no |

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
- **Knowledge base** (`backend/acf/data/equipment_kb.json`): standard equipment for an exact make/model/year range/grade/market (JDM vs NZ-new). Every entry must cite a source that was actually read.

Current KB entries (all `market: JDM`, confidence high):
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

Optional features never cause rejection; they only raise the ranking: CarPlay, Android Auto, lane keep/departure, lane centring, 360° camera, HUD, premium audio, sunroof, electric/memory seats, leather.

## Internal score (0–100, never shown in email)
| Component | Weight | Rule |
|---|---|---|
| Reliability / maintenance tier (estimate) | 25 | Toyota/Lexus 1.0, Honda/Mazda 0.9, Mitsubishi/Hyundai/Kia/Suzuki 0.8, Subaru 0.75, Nissan 0.7, other 0.5 |
| Powertrain | 15 | Hybrid/PHEV 1.0, Petrol 0.7, EV 0.6, Diesel 0.5 |
| Year | 15 | linear from min year to current year |
| Odometer | 15 | ≤ 100,000 km: 1.0 → 0.4 linearly; above: 0.4 → 0 by 200,000 km (allowed, ranked lower) |
| Price | 10 | 2 × share of budget left, capped at 1 |
| Optional features | 10 | confirmed optional features / 6, capped |
| Comfort / size class (estimate) | 10 | e.g. RX 1.0, Harrier 0.9, CX-5/CR-V 0.8, RAV4/Outlander 0.75, C-HR/Vezel 0.5 |

The reliability, comfort, sound-insulation and motion-sickness aspects are **estimates** based on vehicle class and brand track record, not guarantees.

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
