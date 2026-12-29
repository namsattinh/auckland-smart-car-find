# Matching, equipment evidence and validation rules

## Classification (three levels; upgrade 2026-12-01 + owner amendment)
| Class | Rule | Shown |
|---|---|---|
| **confirmed** | Every mandatory rule below is evidenced; verified currently advertised within 26 h (app) or 60 min (email) | app "Confirmed Matches": all qualifying vehicles; email remains subject to its configured send limit |
| **potential** | No evidenced failure, basic facts known, verified active, but at least one mandatory item not yet evidenced (listed per car as "Not yet verified: …") | app "Closest Potential Matches": all qualifying vehicles; email remains subject to its configured send limit |
| **rejected** | An evidenced failure of a mandatory rule (incl. sold/expired/withdrawn) | never |
| unverified | Location, year, body or price could not be read | never |
| availability_unknown | Not verified active recently (temporarily unavailable, verification failed, stale) | never |

My Car Search Matches are a separate, unlimited list (`backend/acf/mysearch.py`, section below). Missing advertisement
text is **never** evidence of absence; unknown equipment alone never rejects a car.

## Mandatory rules (`acf/matching.py::evaluate`)
Owner-adjustable rules come from the Cars-tab filter (`acf/filters.py`, stored in `user_settings.filters_json`,
changed with the app's **Update** button). Defaults are shown in brackets.
1. **Availability:** `active` and verified within `ACF_VERIFY_MAX_AGE_HOURS` (26). Sold/expired/withdrawn → rejected.
2. **Region:** the Cars-tab region list (owner 2026-12-28; default changed 2026-12-29 to Auckland, Hamilton and Waikato; the owner can untick any). Unknown → unverified; a region not selected, or another town → rejected. Towns: `acf/regions.py`.
3. **Body** [RV/SUV, Station wagon] (default since 2026-12-07; was + Hatchback). Choices: RV/SUV, station wagon, hatchback, sedan, coupe,
   convertible, people mover, ute, van. Unknown body → potential (an unknown body whose size is evidenced as ≥ Evoque
   counts as RV/SUV when RV/SUV is selected).
   **Size: no longer a condition (owner decision 2026-12-07).** The former "at least Evoque" rule (length ≥ 4355 mm
   and wheelbase ≥ 2660 mm) neither rejects a car nor leaves an open item; a stored `min_size` is accepted (apps up to
   v3.3.5 send it) and ignored. Cited dimensions are still used for the Space ranking bonus and to treat an unknown
   body with SUV-like dimensions as RV/SUV. Price: the advertised price only; on-road costs (ORC) are never a
   condition and never an open item (shown for information when the dealer states them).
4. **Seats** [5, 6, 7]. Only a seat count stated by the listing (body field, title or variant: "7 seats", "7 Seater")
   counts. Unknown → "Seats not verified" (potential); another count → rejected.
5. **Exterior colour** (filter since v3.10.0, `acf/colour.py` `families`/`check`; owner 2026-12-09): 7 basic colours
   (black, white, grey/silver, red, blue, green, brown/beige/gold). The colour text is reduced to letters and every
   colour word inside it counts ("Light Blue", "Black Blue", "BLUEGREY", "Navy" are blue; "Red with Black Roof" is red
   and black). **Exclude** (default: black, blue) rejects a car whose colour names a ticked colour; a car whose colour
   is not stated passes. **Include** shows only cars whose colour names a ticked colour; "Any" = every colour; a car
   without a recognisable colour is rejected under Include with specific colours. There is no "colour not verified"
   open item any more: only the colour list decides. The colour is read only from the listing, never from a trim or
   model name. The same choice applies to My Car Search.
6. **Year** [from 2016, to Any].
7. **Odometer** [0–120,000 km since 2026-12-08] — a hard filter (owner amendment; replaces the old preference). Unknown → potential.
8. **Price:** the **advertised price** ≤ the maximum in Settings [NZD 35,000]. On-road costs (ORC) are never added
   Since v3.7.0 (owner 2026-12-08) the Cars-tab filter has a price range: `price_from` (default 0; below it → rejected) and
   `price_to` (default 35,000, `pipeline.effective_max_price`). Since v3.7.1 Settings has no price (owner 2026-12-08); whether
   the advertised price includes on-road costs is ignored.
   or subtracted; when stated they are stored and shown separately. Unknown price → unverified.
9. **Fuel / powertrain** [HEV + PHEV] (`knowledge.classify_powertrain`): cited powertrain rules
   (Toyota THS II, Honda e:HEV, Nissan e-POWER, Kia/Hyundai HEV, Mitsubishi PHEV, "PHEV" in title/grade …) give
   FULL_HEV / PHEV / MHEV; the listing's fuel field is trusted for non-hybrids unless the title/grade names a hybrid.
   Mild hybrids (e.g. Suzuki Smart Hybrid) are not HEV. A hybrid of unverified type is accepted when every hybrid
   type is selected, otherwise potential. Dealer boilerplate is ignored (only title + variant are read).
10. **Options** [touchscreen, ACC, BSM, AEB]: every selected feature needs **high-confidence** evidence (listing
    wording or exact-variant standard specification). Absent (listing says not fitted, or NOT_AVAILABLE and not
    retrofittable) → rejected; unknown or only indirect → potential.
11. **Country of origin** [Europe (EU + UK), Japan, Korea; choices also Americas, China] — the brand's home region
    (`filters.origin`, a fixed make → region table; ownership changes such as Volvo/Geely do not change the region;
    MG = China). A make missing from the table → "Country of origin not verified" (potential); other region → rejected.
12. **Engine size** [1.5 L] (default since 2026-12-07; was 2.0 L) — a single choice (1.0 … 4.0 L or Any); a car qualifies when its nominal size
    (cc / 1000 rounded to 0.1, so 1998 cc and 1990 cc = 2.0 L) is ≥ the choice. Read only from the listing itself
    (engine field "1798 cc", or "2.0P", "1.5PEH", "2.4D", "2.5 PETROL" in the title/grade; Mazda grade codes such as
    "20S" are not read). Not stated → "Engine size not verified" (potential); smaller → rejected. Not applied to
    battery-electric cars (no engine).
13. **Trade Me e-mail alerts** (`trademe_email`) can never be re-checked by the app: such listings carry the open
    item "availability not re-checked" and are at most potential. They count as verified only for 26 hours after the
    alert was sent (the alert's own date, not the time it was read). A card without a price keeps price = unknown
    (never guessed), so it is not shown.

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

## Score (`acf/scoring.py`; 0–100, separate from eligibility)
| Component | Weight | Rule |
|---|---|---|
| Reliability | 25 | cited `reliability/assessment` characteristic: good 0.8, average 0.5, concerns 0.2 |
| Running cost | 20 | cited characteristic (same scale) |
| Driving stability | 15 | cited characteristic |
| NVH (noise, vibration, harshness) | 10 | cited characteristic |
| Interior | 10 | cited characteristic |
| Space | 10 | 0.5 + ((length/4355 − 1) + (wheelbase/2660 − 1)) × 2.5, clamped to 0..1 (Evoque = 0.5) |
| Technology | 5 | none evidenced → no value; otherwise 0.5 + 0.5 × min(1, points): LKA 0.4 (or LDW 0.2, never both), 360° camera 0.2, HUD 0.2, premium audio 0.2 |
| Km + value | 5 | 0.7 × km part (1.0 at 0 km → 0.5 at 100,000 km → 0 at 200,000 km) + 0.3 × (1 − price / maximum) |

- A component without cited evidence counts as **0.5 (neutral)** for every car — no brand or country tiers
  (`test_no_brand_or_country_bias_without_evidence`).
- **Evidence completeness** (0–100 %) = the weight of components that have evidence; shown next to the score.
- App display order (v3.7.0, owner 2026-12-08): new cars first, then name (make/model) A–Z, newest year, lowest
  advertised price; a search box narrows the shown list (client-side). The server order below is unchanged (e-mail).
- Ranking — confirmed: **advertised price ascending first**, then suitability score ↓, evidence completeness ↓, id.
  Potential: unresolved mandatory items ↑ (fewer first), then **advertised price ascending**, suitability score ↓,
  evidence completeness ↓, id. This implements the owner's priority: among cars meeting the selected criteria,
  show the cheaper advertised car first; a higher score cannot push a more expensive car above a cheaper qualifying car.
  On-road costs remain displayed separately and do not change the advertised-price eligibility or ranking.
  The score and evidence completeness remain secondary information; they are not the primary price ranking.
- **Accumulating app lists:** the Cars API returns every currently verified active Confirmed and Potential match, not only the top 5/10. A daily search rechecks tracked listings and adds new matches; a previously found vehicle remains in the app while its listing is still verified active and it continues to meet the owner's filters. Sold, expired, withdrawn, or newly rejected listings leave the active lists. The 26-hour verification window remains a freshness/safety rule, not a daily reset.

## Exclusion list (`acf/exclusions.py`, owner 2026-12-09)

Names the owner adds in the My Search tab ("Exclude") hide every listing whose make + model + variant, or advert
title, contains the name once both are reduced to lower-case letters and digits ("Toyota C-HR" = "toyotachr", so
"TOYOTA CHR Hybrid" is hidden too). The filter runs when lists are read: `current_lists` (Cars, Potential, e-mail),
`mysearch.matches`, `unverified_listings`, `missing_prices` and `shortlist.items`. Classification and stored data are
unchanged; removing a name shows the cars again at once.

## Listing limit (`acf/exclusions.py`, owner 2026-12-09)

"Listing limit: N days" (Cars tab, default 30, 1–3650, kv `listing_max_age_days`): a listing whose `first_seen_at` is
more than N days before now is hidden from the same lists as the exclusion list, and from the e-mail, even while its
advert is live. Shortlisted cars are not affected. Nothing is deleted; a larger N shows the cars again.

## My Car Search (`acf/mysearch.py`)
Owner's saved searches (max 20; New & Used / Used / New, make, model by make, year, price, km, body, fuel; no
location). Matches: Auckland, verified active within 26 h, the filter's colour choice, and every range
of the search (a value needed by a range must be known). Not applied: the automatic size, fuel and options rules.
Trade Me e-mail listings and "New" condition (no current source lists new cars) never match. One entry per vehicle
(dedup) with every saved search it matches. Unlimited list; in the email between Confirmed and Potential.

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

## Owner-entered prices (v3.3.2, Trade Me alert cars only)
- A Trade Me alert card without a price has an unknown price ("price unknown"), so the car is not listed.
- The owner may type the price shown on the Trade Me page after opening the link themselves. It is used as the
  advertised price, labelled "entered by you", and stored in `owner_prices`.
- A price in a later alert for the same car replaces the owner's price. Dealer prices are never overridden.

## Duplicates (`backend/acf/dedup.py`; strict since v3.3.1)
- A matching VIN merges two listings, unless their plates conflict (then they are never merged).
- A matching plate merges two listings, unless their VINs conflict.
- Two listings from the same source are never merged (a dealer with two stock numbers has two cars).
- Without VIN or plate, listings from different sources merge only when all of these hold:
  - same make, model and year;
  - both odometers are known, and
  - either the exact same advertised price with odometers within 1,000 km (v3.15.0: a dealer car also advertised
    elsewhere, where the odometer is rounded or updated differently), or the same basic colour with odometers within
    100 km;
  - no conflicting VIN, plate or colour. Colours are compared by basic family ("Pearl White" = "White"; "White" vs
    "Silver" conflicts); a colour name without a recognisable family proves nothing either way.
- A similar title, price or mileage alone never merges two cars.
- Groups use complete linkage: every member must match every other member, so A≈B and B≈C never chain A to C.
- Representative listing: active first, then most recently verified, then cheapest advertised price.


## Recently sourced model dimensions (2026-12-04)

The reference comparison remains length **and** wheelbase against the 2013 Evoque (4,355 mm / 2,660 mm). New exact-scope evidence in `backend/acf/data/vehicle_knowledge.json`:
- Toyota Corolla Fielder E160: 4,400 / 2,600 mm — fails on wheelbase.
- Jeep Renegade 4xe (NZ brochure years 2023–2024): 4,249 / 2,570 mm — fails both.
- GWM Haval H6 B01 (NZ-new, 2022–2023): 4,653 / 2,738 mm — passes size only; eligibility still depends on all other filters and evidence.

Do not generalise the H6 HEV equipment facts to petrol, PHEV, non-NZ-new or 2025-facelift vehicles.

## Still tracking (inconclusive checks, app only)
A listing whose latest check was inconclusive (`temporarily_unavailable`, `verification_failed`, `unknown`) is never
confirmed/potential and never emailed. It appears in the app's labelled "Still tracking" section only if it was
evaluated, is not rejected for a stable reason under the current filter, and was verified active within
`ACF_UNVERIFIED_KEEP_DAYS` (default 7). A later successful check returns it to the normal lists; sold/expired/withdrawn
retires it.

## Facts the server finds by itself (owner 2026-12-07)
When an advert does not state the engine size or the seat count, the server fills them in this order, never guessing:
1. the car's own advert (title, grade, specification fields);
2. curated model-code facts in the Vehicle Knowledge Database (`specs`: powertrain, engine_cc, seats, cited source);
3. **learned facts** (`acf/learning.py`, table `learned_specs`): after every scheduled collection the server reads the
   adverts it has already collected (no website is opened, no search engine) and, per make + model + year +
   powertrain, stores a value that adverts from **at least two different sources** state with **no advert stating
   another value** (engine size compared as the nominal litres; the smallest exact cc is kept). A later contradiction
   turns it into `conflict` and it is no longer used. Equipment (ACC, BSM, AEB, touchscreen) is never learned this way
   because it varies per grade and per car; it needs the car's own advert or exact-variant knowledge.
The diagnostic `acf gaps` (deploy workflow action `gaps`) reports the learned/conflict counts.

## Price vs the market (owner request 2026-12-11, v3.16.0)
Informational only: it never changes a car's level, the lists or the e-mail. For each car the app shows
`market_pct = round((advertised price − median) / median × 100)`, where the median is taken over the advertised prices
of **similar cars currently held on the server** (every source, still advertised, whether or not they pass the owner's
filter): same make and model (case/punctuation-insensitive), same fuel type (petrol, diesel, hybrid, plug-in hybrid,
electric), model year within ±1 and odometer within ±30,000 km. Each physical vehicle counts once (cross-listed
duplicates share a vehicle id) and a car is never compared with itself. Fewer than 3 similar cars, or no price,
year or odometer ⇒ `None`, and nothing is shown. ORC is never added or subtracted. Defaults in `acf/market.py`
(`YEAR_WINDOW`, `KM_WINDOW`, `MIN_COMPARABLES`); tests in `tests/test_market.py`.
