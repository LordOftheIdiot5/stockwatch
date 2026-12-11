# A01-22 — Real economy data expansion — 2026-12-11

Status: partial research delivery, not a production release. Base f907cc77ef8b7c0911d14f5b20208f78a8abacee; lead checkpoint b77f7a348bec09e7d2276b50609ebbce96b1ca05. All newly collected records are held. No added spending, schedules, source activation, company admission, data collection execution, or deployment.

## Exact artifacts and handoff
- medicine-batch.json: commit d2807826720a2f8a50bc0cb6cb88acd43a5db27a, blob e1de14e00dd94e8dff52e7284bb68eeda7e9d31a; incremental PR #534 comment 7608915453.
- transport-aviation-batch.json: commit 3f9ce8dd6099bcd6ac499274ce2570d355b268cc, blob 8e84168b71acea17d197dadc190388acded16a3c.
- incremental-handoff.json: commit 208f94da13ed4fdc023ea8e2f29c4de7d4af4045, blob a41a401d972e1836c3ff3cb5ec8a0b7f3eff9ae5; PR #534 comment 7609018045. Direct A03/lead coordination request posted; acknowledgment not received/verified. No open dedicated A03-04 PR located; shared PR used. A03 should use final handoff allowlist rather than the pre-reconciliation candidate list in the original batch.
- Existing 21 Medicine rows have previous exact authorization a0ec89592ec4959ab1581ede5036181a9f81f905 (blob 1b0a23d95dd4c2650ea147248b005640339a3ba6); no new authority granted. Preserve existing approved 150 SSB rows/34 series and AV01.

## Coverage and results
| Area | Increment | Result/limit |
|---|---:|---|
| Medicine project scopes | 6 | 27 inherited + 6 new = 33; not all reverified, not cleared |
| Medicine bed observations | 12 | DE/SE/DK/FI 2022–24, three separate publication vintages, rounded |
| Equipment procurement | 1 signed service contract + 1 award-decision lead | Hull Elekta GBP105,668.30 ex VAT; NI GBP550,000 decision, signature not verified; no evidence 10 verified awards target met |
| Finland medicine prices | 6 package-specific snapshots | Kela 2026-12-01 database footer, no effective dates or current eligibility |
| Road/rail project scopes | 6 | 21 inherited + 6 new = 27; three below target |
| Road/rail observations | 21 | EU aggregates and selected countries; ORR Great Britain fiscal/quarter/annual metrics, not all six countries or 10 years |
| Aviation observations | 130 | 50 UK CAA full-year observations (five measures 2016–25), five YTD, EU airport/cargo, SAF, manufacturer and airline facts |
| Aviation projects | 2 | Luton/Gatwick consent, not delivered capacity |
| Aviation commercial events | 3 | issuer reported CFM parts/MRO, MAX10 order/delivery expectations, fleet/engine sourcing; use exact packet definitions |
| Company candidates | 3 | CFM International, Chiltern Railways, London Luton Airport Ltd; registry/ownership unresolved, no admissions |

163 observation references (12 + 151); one incoming EU 2025 freight 14.8m tonnes duplicate already in AV01, retained as evidence but excluded from additive allowlist. Remaining 162 distinct incoming IDs after known overlap; not a comprehensive deduplication against every historical dataset. Proposed 41 observation IDs and 12 project IDs for exact lead review, zero newly approved records. 33 source-register entries across two batches, not asserted unique sources. No coordinates verified.

## Key commercial signals
- Hull equipment support end-of-life statement is a replacement research lead, not a replacement order. Two earlier held award notices could not be reopened, including Edinburgh retry; Hull PDF text readable but screenshot failed. No independent verification of all inherited awards.
- UK hospital full-scheme bands use January 2025 estimates; progress uses 2025/26 report, not contractor prices. Government annual report OGL v3 confirmed visually; third-party exceptions still apply. Rights revision in later packet supersedes initial unresolved status, without modifying historical batch.
- EU 2025 rail passenger-km +2.6%, freight tonne-km -1.8%; separate scope, different metrics. UK HS2 estimated programme cost in 2025 prices versus nominal spend: no subtraction. East West Rail funding commitment not whole project/contract price.
- Airbus 793 and Boeing 600 aircraft delivered 2025; backlog, gross/net orders, rates and delivered units remain distinct. Boeing segment operating loss persists. Lufthansa and Ryanair profit definitions/financial periods differ; no ranking. Ryanair CFM parts/MRO agreement, planned facility dates, MAX10 delivery expectations not confirmed actual capacity.
- UK SAF reported 398m litres vs certified 320m, 2.2% share of UK fuel; separate compliance and physical quantities. UK CAA/issuer rights not resolved.

## Rights and Discovery
Source URLs, locators, observed dates, release/vintage, definitions, units, rights references and row restrictions in JSON. Eurostat statistical aggregates candidate subject to general terms/third-party exceptions and attribution/adaptation disclaimer. GOV.UK Crown OGL factual candidate only. ORR portal source-specific terms, CAA, Kela, and issuer material remain held. Public candidates require explicit exact source/row/field/blob review; no new authorization. No raw source bytes archived. Discovery input contract only, no algorithm execution: period/frequency/unit/geography/scope/vintage/precision and revision flags must agree; no automatic anomaly scoring or ranking; no fuzzy entity joins, no fabricated map coordinates, no current medicine prices. Counter-evidence and historical references retained.

## Outstanding objectives / priority
P0: lead approval of proposed 41 observation + 12 project IDs, A03 review acknowledgment; independently verify award notices and exact rights. P1: original effective-dated DMP workbook and Norway/Sweden/Denmark/Finland/Germany/UK medicine histories (Finnish snapshot only added here); 5–10 years official healthcare activity/capacity, additional clinical and regulatory milestones, additional signed hardware awards and actual commissioning; at least three new rail scopes, country-level historical passenger/freight/network/investment series, supplier evidence, delivery/materials and geographic records; reconcile airline reporting, engine/leasing/fleet actual deliveries, source permissions. No new regulatory event, geography, verified installation or leasing series in this delivery. Targets are objectives, not assertions. 

## Verification
10 + 14 + 8 = 32 direct V8 checks passed on packets/pinned connector readback, zero failures; not native CI, live website, A03 integration, or exhaustive independent verification. Original inputs preserved and known AV01 overlap excluded in final handoff. Production, approved datasets and 521-company benchmark unchanged by this branch.
