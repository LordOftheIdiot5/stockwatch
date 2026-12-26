# Full SEC reported-input ratio coverage — 2026-12-10

Pinned source and retained archive head: d04331d7436c5df0f860d7fbbbbd9097de1c84a7. Re-executed exact fetched normalizer and ratio engine in isolated JS (import/export wrappers removed only) across four disjoint index ranges. No new acquisition.

| Range (zero-based, end exclusive) | Issuers | Periods | Issuers with periods | Operating margin | Net margin | Operating cash margin | FCF margin | Liabilities/assets | Stockholders equity/assets | Missing | Ambiguous |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0–14 |14|83|14|77|73|77|59|20|30|138|24|
| 14–28 |14|75|13|25|34|40|31|24|27|177|92|
| 28–42 |14|82|14|49|55|60|30|22|34|208|34|
| 42–56 |14|84|14|52|70|67|52|22|23|162|56|
| Total |56|324|55|203|232|244|172|88|114|685|206|

1,053 of 1,944 ratio slots available (54.17%); 891 unavailable (685 missing concept, 206 ambiguous concept). Zero processing exceptions; one issuer lacks eligible annual periods. Latest eligible period counts, denominator 56 issuers: operating margin 35, net margin 40, operating cash margin 43, FCF margin 30, liabilities/assets 44, stockholders equity/assets 49. The 206 ambiguous slots may overlap underlying revenue facts across multiple ratios and do not represent 206 distinct accounting problems.

The exact-head native workflow 48441633525 failed with 186 shared JS tests passing and one failing: old ratio fixture expected incompatible-period result for malformed Assets duration, while newly integrated reviewed taxonomy check correctly throws invalid_observation_period_type at snapshot boundary. Update regression expectation, preserve fail-closed code, add separate corpus test with evidence and exact arithmetic checks plus historical cutoff. New native CI pending.

Next priorities: resolve exact revenue definition by issuer/period/filing rather than aliasing; distinguish absent retained concepts from available facts in other filing vintages without filling across filings; review balance sheet coverage and definitions; retain Norwegian liabilities block. Candidate future concepts: current assets/current liabilities, inventory, receivables, tax expense/pre-tax income, interest expense, short-term debt/lease scope, noncontrolling interests, beginning-period assets/equity and depreciation/amortization. These are proposed data requirements, not verified taxonomy mappings, source availability or ingestion authorization. ROIC, ROA/ROE, liquidity and valuation remain unimplemented. Valuation requires separately authorized time-aligned price/share data. No production, scheduling or infrastructure changes.
