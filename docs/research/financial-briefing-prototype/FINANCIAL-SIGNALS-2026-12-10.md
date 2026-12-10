# Financial signal research pilot — 2026-12-10

Fixed three-issuer retained packet. 13 heuristic rules per issuer; thresholds are proposed research defaults, not calibrated and not a buy/sell recommendation. Recomputes selected financial inputs from exact tag/unit/accession/period matches, verifies derived fields and refuses malformed packet identities. Source blob identifier is not an independent cryptographic verification of bytes. Accounting review and N48 integration remain outstanding.

| Issuer | Triggered | Unavailable | Not triggered |
|---|---:|---:|---:|
| DELL | 6 | 2 | 5 |
| NVDA | 5 | 4 | 4 |
| WMT | 6 | 1 | 6 |

## DELL

Triggered: revenue_growth, margin_expansion, cash_conversion_deterioration, free_cash_flow_growth, noncurrent_long_term_debt_growth, negative_book_equity.

Unavailable: long_term_debt_component_growth, revenue_acceleration.

## NVDA

Triggered: revenue_growth, margin_expansion, cash_conversion_deterioration, long_term_debt_component_growth, noncurrent_long_term_debt_growth.

Unavailable: free_cash_flow_decline, free_cash_flow_growth, capital_expenditure_pressure, revenue_acceleration.

## WMT

Triggered: operating_profit_net_income_divergence, cash_flow_earnings_divergence, free_cash_flow_decline, capital_expenditure_pressure, long_term_debt_component_growth, noncurrent_long_term_debt_growth.

Unavailable: revenue_acceleration.

30 direct JavaScript checks executed in connector runtime, not native Node acceptance. The committed runner provides a local reproduction path. No authority for production, publication, valuation, or automatic alerts. No new schedule or source retrieval.
