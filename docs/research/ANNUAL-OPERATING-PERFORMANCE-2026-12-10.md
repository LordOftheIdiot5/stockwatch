# Annual operating performance research — 2026-12-10

Purpose: general corporate financial analysis, not suspicion ranking, misconduct detection, reporting to authorities or investment recommendations.

Source: five immutable BRREG corporate snapshots indexed by docs/research/snapshots/brreg-2026-12-09-index.json, source-specific NLOD attribution in snapshots. All five expected blob hashes checked. Exact committed adapter a7a911d8739a7da173fb57d4eef6a7082889e8f2 / fb1eaf13c0810efff7f7b74179c2bf86d549410d. Sixteen isolated JS tests passed and source/test exact readback confirmed.

## Actual retained 2024–2025 consolidated annual comparison
```json
{
  "total": 25,
  "comparable": 22,
  "revenueOnly": 0,
  "blocked": 3,
  "revenue": {
    "increased": 15,
    "decreased": 7,
    "unchanged": 0
  },
  "margin": {
    "increased": 8,
    "decreased": 14,
    "unchanged": 0
  },
  "reasons": {
    "currency-mismatch": 1,
    "accounting-standard-mismatch": 1,
    "missing-or-nonpositive-revenue": 1
  }
}
```

Comparison requires identical orgnr, group scope, currency, accounting-standard label, adjacent calendar-year reporting periods, distinct source records and exact reported metric definitions. Exact decimal BigInt arithmetic with rounded basis-point display, exact direction even below rounding precision. Missing or nonpositive revenue blocks ratios; missing operating result permits revenue-only. The input is assumed previously normalized and source-qualified; this is not identity reauthentication, audited accounting, proof of continuity of consolidation perimeter, organic growth or inflation adjustment. No new financial facts or external data calls. Aggregate results are descriptive of a selected 25-company pilot, not a representative economic sample.

## Next research architecture
1. Source evidence and identity layer; preserve original records, periods, units, taxonomy, publication vintage and retrieval date.
2. Comparability and coverage layer; show reasons why data is unavailable or not comparable.
3. Neutral descriptive financial metrics: growth, operating margins, capital structure and cash flow only where compatible evidence exists. No cross-currency or cross-scope assumptions.
4. Context layer: sourced corporate announcements, accounting changes and sector indicators, distinguishing reported versus derived measures; no automated adverse conclusions.
5. Point-in-time research evaluation and historical backtests, with explicit coverage limits and no lookahead. BRREG acquisition date does not establish original filing date.
6. Read-only shared API after CF-M05 gates; existing sites may present sourced financial metrics and aggregate summaries. No remote deployment, new recurring jobs or extra infrastructure approved.

Existing archive count 34,348 observations, not independent issuer-period measures; SEC records include repeated reporting vintages. Finnish and UK financial ingestion still pending. Native JS acceptance remains outstanding.
