# A01-23 — Historical data, supply-chain and project intelligence
As-of 2026-12-11. Research-only; no release, admission, collection activation, spend, schedules, or deployment. Parent ba856f12a1c35c907078b3bb94b5ed05d0db6f3c; coordination checkpoint 61876e903cc180b3d32d1d30e1cb4096d38ff2d7. A02 platform pin 21c9655159a315edf83c6a9a952afac5f22296b2. Prior 53-row approval remains confined to 0063ce3691576aca6d0a473e10600c3810b989d0.

## Immutable authored evidence and handoff
| Packet | Exact commit containing version | Git blob | UTF-8 byte length (connector text) |
|---|---|---|---:|
| historical-medical.json | a40af96665c4cd1b0cbdc8afd912f099ff58873f | ffe1066478b95e7ba1b53b304a0e19b36e7f41ac | 163006 |
| commercial-saf-isotopes.json | c810b024c989b6923918ad726b795011366ce93b | adbd7578c440ff76a05b9fda1167cb545fd6e9ba | 75571 |

First A02/A03 handoff: PR #534 comment 7623340785. Final handoff uses the corrected commercial version above; earlier commercial commit 2f34759511092c4a1000ecfca742d00c865608f5 is superseded. Source locators and dates in packets; original source byte hashes and byte lengths unavailable, not fabricated. Git blob identities pin authored evidence rather than proving source-document immutability.

## Delivered
- 132 historical/official or issuer statistical observations: Germany national hospital 80 indexed cells over 2015–24 (hold pending direct re-read), 8 separate 2025 national cells, 27 staff headcounts over 2015–23; Avinor 10 issuer cells 2021–25 (not national), Sweden 7 rail 2025 cells. No six-country harmonized panel or complete rail time series. Previous A01-22 UK aviation history not duplicated. 
- 9 UK tariff-month references, 3 August Rybelsus source-page rows proposed for exact review; 6 PDF price rows held pending visual verification. Tariff reference not private retail or current price. No new non-UK effective-dated prices; no DMP workbook recovery.
- 2 FDA first generic approval records (Ionetix Ga-68 gozetotide, Lantheus Lu-177 dotatate), not proof of commercial availability.
- 47 exact proposed rows: 42 observations +3 tariff refs +2 regulatory events. All held; field allowlists in historical packet. No automatic comparison eligibility; no expansion of prior approval.
- 22 SAF observations; 11 facility scopes, eight SAF capacity/supply/finance/production events, two isotope supply events, 18 Eckert & Ziegler financial measures, 13 company research candidates, five evidence/counterevidence findings. 28 commercial source-register entries. Targets of 10 producer/facility scopes and five events met at research-evidence level, not proof of 11 operational refineries.
- Four distinct proton therapy project scopes (Connecticut, Dubai, Taipei Tri-Service, Greater Poland) and five additional reported signed procurement scopes (four IBA, one Croatia Elekta order). Prior project inventory 33 +4 =37 research scopes; prior full verification not independently repeated. New procurement scopes are issuer-reported signing, not authenticated signed contracts. 10 fully verified signed equipment/service award target not certified. Three previously held notices remain held after retrieval failures. Connecticut buyer approval, installation and opening milestones retained separately from supplier contract. No new coordinates or award values inferred.

## Findings and counterevidence
1. EU reported SAF 1.1m tonnes (2.79% of reported aviation fuel). UK certified 320m litres (2.2%). China feedstock origin 61% EU, 68% UK; distinct denominators, not finished fuel imports. Incomplete distributions and rounded shares preclude full concentration calculations. 15 UK SAF suppliers; 14 solvent suppliers met obligations without buyout. 67m remaining certificates eligible for carryover, not proof of actual carryover.
2. Neste actual production 526/841kt (2024/25), sales 412/867kt. Feedstock cost pressure; group output not site utilization. Do not sum mixed feedstock processing, renewable diesel, combined output, planned or dedicated SAF nameplate capacities. IATA estimates/projections remain non-actual.
3. TotalEnergies/Air France-KLM up-to 1.5m tonnes through 2035 replaces/expands earlier MoU, not additive. JetBlue options separate from firm volume; DHL blended and neat volume are same agreement and not deliveries.
4. Eckert & Ziegler FY25 sales EUR312m, adjusted EBIT EUR77.7m; nine-month 2026 operating cash flow fell to EUR30.8m from 39.7m. Clinical isotope supply agreements do not prove commercial volumes or realized sales. Segment sales not additive; no clinical efficacy conclusion.
5. Poland audit highlights underutilized existing capacity; project contract/order evidence does not prove installed capacity, first treatment or guaranteed demand.

## Review requests
A02: map only exact reviewed rows to existing contract. Validate distinct metric/denominator, flags, vintage, unit, licensing, source resolution and duplicates; all comparisonEligible false in incoming data. A03: build review presentation for 47 proposed historical rows, hold other rows including all new commercial evidence. Distinguish certified/reported/production/estimated/contracted and project stages; request exact lead source/row/field approval before public integration. Existing approved 53 rows not touched. New UK DfT facts OGL candidate for subsequent exact review; EASA/issuer rights not cleared. No new provider, actual admission, or release.

## Verification receipt
12 initial historical structural checks; 13 initial commercial checks; six follow-up source/readback checks (including metric corrections and prior project/award ID review); eight final readback structural checks. All passed in this limited review. No native CI, cryptographic source verification, live browser acceptance or existing Discovery execution. Final readback checks: historical blob exact; commercial blob exact; proposal 47; commercial all held; no new current price rows; SAF target counts; no cross-sector coordinate claims; supplier/carryover corrected.

## Remaining work
P0 direct official source-cell retrieval and six-country historical health/rail/aviation panel; UK and EU full feedstock distribution files; resolve prior held procurement instruments; independent buyer and signed-award verification. P1 source-specific rights, company identity reconciliation, operational capacity and site actual output, contract delivered volumes, medical price-effective series and clinical trials. No actual company admission. No data imputation.
