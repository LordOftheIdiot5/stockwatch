# SEC annual cash-flow full-corpus acceptance — 2026-12-10

Scope: retained index at 92774c3226be95f5f241256171e8cb22f9dc0e2e, collected 2026-12-09T06:08:28Z. Eight-issuer pilot plus six additional disjoint eight-issuer batches, using the exact committed normalizer and cash-flow calculation in isolated JavaScript. 56/56 normalized, 33,307/33,307 observations reconciled. No fresh source requests, no source facts imported. 17 synthetic tests passed in preceding stage; native full-corpus test committed but execution not yet confirmed.

| Batch (index order) | retainedRecords | annualPeriods | freeCashFlowPeriods | conversionPeriods | latestWithFCF | latestWithConversion | latestMissingCapex | latestMissingIncome | latestUnavailable |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1–8 | 5496 | 47 | 35 | 42 | 6 | 7 | 2 | 1 | 0 |
| 9–16 | 4541 | 42 | 36 | 36 | 6 | 6 | 1 | 0 | 1 |
| 17–24 | 4726 | 48 | 30 | 33 | 5 | 7 | 3 | 1 | 0 |
| 25–32 | 4662 | 45 | 28 | 40 | 5 | 8 | 3 | 0 | 0 |
| 33–40 | 3675 | 46 | 16 | 46 | 3 | 8 | 5 | 0 | 0 |
| 41–48 | 4982 | 48 | 36 | 42 | 6 | 7 | 2 | 1 | 0 |
| 49–56 | 5225 | 48 | 42 | 41 | 7 | 7 | 1 | 0 | 0 |
| Total | 33307 | 324 | 223 | 280 | 38 | 50 | 17 | 3 | 1 |

## Coverage and remediation inventory

- Latest annual FCF: 38/56. 17 lack the exact PP&E payments concept; one lacks an annual period.
- Latest annual operating cash / net income: 50/56. Three lack the exact net-income concept; two have a nonpositive denominator; one lacks an annual period.
- Missing capex: XNAS:NVDA, XNAS:AMZN, XNYS:ANET, XNYS:CVX, XNYS:COP, XNYS:NEE, XNYS:GE, XNYS:GEV, XNYS:LMT, XNYS:FDX, XNYS:JPM, XNYS:BAC, XNYS:MS, XNYS:V, XNYS:HD, XNYS:LLY, grid:XNYS:HUBB.
- Missing net income: XNAS:AVGO, XNYS:CAT, XNYS:MA.
- Nonpositive net income denominator: XNAS:INTC, grid:XNYS:CLF. Ratio deliberately unavailable; this is not missing financial evidence.
- No annual period: XNYS:XOM. Review retained issuer identity/filing history and source coverage separately; do not silently alias earlier issuer identifiers.

These are data quality categories, not suspicion rankings. Do not fill missing values with zero, combine mismatched periods, infer equivalent concepts from labels or interpret a cash conversion ratio as evidence of wrongdoing. The simple FCF formula is not an issuer-defined metric and is particularly limited for financial institutions. Alternative taxonomy concepts need exact namespace/definition, fiscal period and original document evidence; acquisition should use existing permitted source and migration gates. No expansion of provider access or resource consumption authorized.

## Reproducibility

tests/shared-sec-cash-flow-corpus.test.mjs validates source lineage, exact calculations, cutoff and dynamic index totals in native Node against the repository archive. It is not yet native accepted. Snapshot counts above describe this retained vintage only; later archive versions will differ. Next: resolve taxonomy concept gaps, followed by point-in-time revision research and ratios.
