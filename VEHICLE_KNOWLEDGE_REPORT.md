# Vehicle Knowledge Database — coverage report

_As of 2026-11-30 (NZDT). Source of truth: `backend/acf/data/vehicle_knowledge.json`, synced into the knowledge tables;
live counts are at `GET /api/v1/knowledge/summary` and `GET /api/v1/research/backlog`._

## Sources actually read (all manufacturer, official)
| Source id | Document |
|---|---|
| toyota-2016-12-14-chr-launch | Toyota, *Toyota Launches the New C-HR* (Japan), 14 Dec 2016 (EN + JP) |
| toyota-2014-11-26-tss | Toyota, *Toyota Safety Sense C / P* announcement, 26 Nov 2014 |
| toyota-2019-04-10-rav4-launch | Toyota, *Toyota Rolls Out All-New RAV4* (Japan), 10 Apr 2019 |
| mazda-2016-12-15-cx5-kf-release | Mazda, 新型「マツダ CX-5」を発表 incl. equipment table (主要装備), 15 Dec 2016 |
| nissan-2017-06-08-xtrail-propilot | Nissan, *X-Trail with ProPILOT* (Japan), 8 Jun 2017 |
| honda-2016-02-25-vezel-mc | Honda, 「VEZEL」を一部変更し発売 (Honda SENSING grades), 25 Feb 2016 |
| ancap-2021-hyundai-tucson-nx4 | ANCAP technical report, Hyundai Tucson (May 2021 onwards, all variants; NZ from July 2021) |
| kia-manual-mq4-fca | Kia owner's manual (MQ4 Sorento): Forward Collision-Avoidance Assist = automatic emergency braking |
| hyundai-manual-fca | Hyundai owner's manual: Forward Collision-Avoidance Assist = automatic emergency braking |

Read but **not used**, because they do not apply to the exact variant:
- the current-model Vezel FAQ (2021+);
- the Mazda CX-30 Japan release (no per-grade table in the HTML);
- a US Mazda Connect manual ("touch panel — some models").

## Variants and mandatory-equipment status
| Variant | Years | Touchscreen | ACC | BSM | AEB | Other |
|---|---|---|---|---|---|---|
| Toyota C-HR (all grades) | 2016–2019 | UNKNOWN | STANDARD | UNKNOWN | STANDARD | LDA standard |
| Toyota C-HR G / G-T | 2016–2019 | UNKNOWN | (all) | STANDARD | (all) | |
| Mazda CX-5 KF (all grades) | 2018–2020, or 2017 "New Shape" | UNKNOWN | — | — | STANDARD | |
| Mazda CX-5 KF PROACTIVE / L Package | 2018–2020, or 2017 "New Shape" | UNKNOWN | STANDARD | STANDARD | (all) | LAS standard |
| Toyota RAV4 XA50 (all grades) | 2019–2021 | UNKNOWN | STANDARD | UNKNOWN | STANDARD | Lane Tracing Assist standard |
| Nissan X-Trail T32 MC 20X | 2018–2020 | UNKNOWN | **OPTIONAL** (ProPILOT) | UNKNOWN | UNKNOWN | lane intervention optional |
| Honda Vezel RU "·Honda SENSING" | 2016–2018 | UNKNOWN | UNKNOWN | UNKNOWN | UNKNOWN | identified only; components of the 2016 Vezel Honda SENSING not yet sourced |
| **Hyundai Tucson NX4 (NZ-new)** | 2021– | UNKNOWN | UNKNOWN | UNKNOWN | **STANDARD** | LKA, LDW standard (ANCAP, all variants) |

All rows above are JDM except the Tucson NX4 (NZ-new). The owner's-manual sources are used only to recognise
"Forward Collision-Avoidance Assist" in listing text as AEB (the bare abbreviation "FCA" is not accepted).

Totals:
- 9 variants, 6 sources;
- equipment facts by state: 14 STANDARD, 2 OPTIONAL, 0 NOT_AVAILABLE;
- UNKNOWN is the implicit default.

Variants with **complete** mandatory evidence: **none** (touchscreen is the gap for every JDM variant).

## Why touchscreen is the common gap
Japanese-market cars of these years mostly left the factory without a standard head unit (dealer or maker option, or aftermarket). Manufacturer documents therefore cannot prove a touchscreen in an individual imported car. It needs evidence about that vehicle:
- explicit wording in the listing;
- dealer confirmation;
- (not yet automated) careful photo review.

This is why the knowledge base never infers a touchscreen for these variants.

## Effect on the live data (fresh 2 Cheap Cars run, 2026-11-30 13:59–14:03 UTC, 91 active listings)
| | V1 rules (earlier run) | V2 (knowledge + three levels) |
|---|---|---|
| Confirmed | 0 | 0 |
| Potential (shown separately) | — (36 hidden as "unverified") | **37** |
| Rejected | 54 | 54 (38 outside Auckland, 14 not SUV, 2 over budget) |

Listing identification:
- high (grade-specific variant): 21 listings;
- medium (generic variant): 13 listings;
- none: 57 listings.

Mandatory feature states among the 37 potential matches:

| Feature | Present (listing) | Inferred (standard spec) | Unknown |
|---|---|---|---|
| ACC | 8 | 12 | 17 |
| AEB | 10 | 12 | 15 |
| BSM | 0 | 6 | 31 |
| Touchscreen | 0 | 0 | 37 |

Potential matches by number of open items:
- 1 open item: 6 (4 × C-HR Hybrid G, 2 × CX-5 20S Proactive New Shape; touchscreen only);
- 2 open items: 6;
- 3 open items: 2;
- 4 open items: 23.

## Korean vs Japanese — evidence-based comparison (owner addition, 2026-11-30)
Rules applied (docs/MATCHING.md, tested in `tests/test_matching.py`):
- No brand, country or origin tiers. Reliability uses only cited variant evidence; without it every vehicle gets the same neutral value (0.5).
- SUV detection is brand-neutral. A "Station Wagon" body with an unknown model is *unknown* (never shown, never rejected), not "not an SUV".
- Korean equipment terms are recognised: Forward Collision-Avoidance Assist (AEB), Blind-Spot Collision Warning/Avoidance (BSM), Smart Cruise Control (ACC), Lane Following Assist / Highway Driving Assist (lane centring).

Live result (real data, run 4, 2026-11-30 15:05–15:28 UTC, re-evaluated with the final rules; 2 Cheap Cars from run 3):

| | Korean (Hyundai/Kia/Genesis/SsangYong) | Japanese | Other |
|---|---|---|---|
| Confirmed | **1** (2021 Kia Seltos 2.0P, NZD 25,800 drive-away) | 0 | 0 |
| Potential | 34 | 59 | 22 |
| Potential, one open item away | 4 | 9 | 1 |
| Average open items per potential car | 3.71 | 3.08 | 3.73 |

Why Korean cars have more open items on average: Hyundai NZ listings carry no trim or equipment list, and no
Korean NZ-new variant except the Tucson NX4 has cited standard-equipment knowledge yet. This is a knowledge gap,
not a vehicle judgement. The one confirmed vehicle is Korean; all four features were stated in its listing text.

Not yet evidenced, so not used for any vehicle of any origin:
- per-trim standard equipment for Santa Fe (incl. Hybrid), Tucson (touchscreen/ACC/BSM per trim), Kona Hybrid, Sorento (incl. Hybrid/PHEV), Sportage (incl. Hybrid), Niro (HEV/PHEV), Seltos, Genesis SUVs;
- recalls, reliability, NZ running/parts costs, noise, ride and motion-sickness comfort, cargo space vs Range Rover Evoque.

These are tracked as research tasks. They will be filled only from sources actually read (manufacturer NZ
spec sheets, ANCAP, NZTA/Waka Kotahi recall data), equally for Japanese and Korean models.

## Research backlog (automatic)
Each unresolved mandatory item of a potential match creates or refreshes a `research_tasks` row.
- Priority favours vehicles one step from confirmation, then the number of listings affected.
- Current open tasks: 91 (66 `no_variant_knowledge`, 25 `feature_unknown`).
- Top tasks: touchscreen for C-HR G and CX-5 Proactive; BSM for C-HR S; Vezel Honda SENSING components.

## Capabilities and limitations (honest)
- **Production (on the VM, without Claude):**
  - identifies variants;
  - applies stored knowledge;
  - creates and prioritises research tasks;
  - re-classifies listings whenever knowledge changes.
- **Not automated:** reading new manufacturer documents. No permitted, structured specification source or free API was found, and no paid AI is used. Research tasks are resolved in development sessions (Claude or a human) by adding cited entries to the JSON; the next run re-classifies affected listings automatically.
- **Not yet covered:**
  - NZ-new variants other than the Tucson NX4;
  - reliability, ownership-cost and driving-characteristic records (the tables exist, `variant_characteristics`, but are empty; the ranking still uses the documented estimate tiers in docs/MATCHING.md);
  - ANCAP ratings.
