# SEC annual cash flow pilot — 2026-12-10

Neutral reported financial research; no misconduct inference or investment recommendation. Uses existing normalized SEC archive only, no external acquisition. Source adapter commit fdbac00a9a7f845a9725dba51d7781b3faad2636; cash flow module blob e7ef0347f3a4f618c8d9ebe5c3ed4edaed7e63e4. Seventeen isolated JavaScript fixture tests passed and exact source/test readback confirmed. Native CI coverage is not yet confirmed.

## Eight-issuer pilot (first eight entries in retained index, not representative)

```json
{
  "issuers": 8,
  "retainedRecords": 5496,
  "annualPeriods": 47,
  "freeCashFlowPeriods": 35,
  "conversionPeriods": 42,
  "latestWithFCF": 6,
  "latestWithConversion": 7,
  "latestMissingCapex": 2,
  "latestMissingIncome": 1,
  "latestUnavailable": 0
}
```

Latest annual period per issuer, USD decimal strings; null means unavailable, not zero.

| Listing | Period end | Operating cash | PP&E payments | Derived FCF | Net income | Source |
|---|---|---:|---:|---:|---:|---|
| XNAS:NVDA | 2026-01-25 | 102718000000 | missing | unavailable | 120067000000 | https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/0001045810-26-000021-index.htm |
| XNAS:AMD | 2025-12-27 | 7709000000 | 974000000 | 6735000000 | 4335000000 | https://www.sec.gov/Archives/edgar/data/2488/000000248826000018/0000002488-26-000018-index.htm |
| XNAS:AVGO | 2025-11-02 | 27537000000 | 623000000 | 26914000000 | missing | https://www.sec.gov/Archives/edgar/data/1730168/000173016825000121/0001730168-25-000121-index.htm |
| XNAS:MSFT | 2026-06-30 | 182935000000 | 115948000000 | 66987000000 | 133749000000 | https://www.sec.gov/Archives/edgar/data/789019/000119312526323660/0001193125-26-323660-index.htm |
| XNAS:AAPL | 2026-09-26 | 145097000000 | 9041000000 | 136056000000 | 132175000000 | https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/0000320193-26-000026-index.htm |
| XNAS:GOOGL | 2025-12-31 | 164713000000 | 91447000000 | 73266000000 | 132170000000 | https://www.sec.gov/Archives/edgar/data/1652044/000165204426000018/0001652044-26-000018-index.htm |
| XNAS:AMZN | 2025-12-31 | 139514000000 | missing | unavailable | 77670000000 | https://www.sec.gov/Archives/edgar/data/1018724/000101872426000004/0001018724-26-000004-index.htm |
| XNAS:META | 2025-12-31 | 115800000000 | 69691000000 | 46109000000 | 60458000000 | https://www.sec.gov/Archives/edgar/data/1326801/000162828026003942/0001628280-26-003942-index.htm |

Annual forms only, duration 350–380 days, exact concept, USD unit, issuer, reporting dates and single selected accession; select latest retained relevant annual filing by filed date at cutoff; block same-day multiple accessions, multiple period starts, duplicate concepts, invalid facts. No fill from earlier filing. Negative capex not reinterpreted; FCF = operating cash less reported PP&E payments, not issuer-defined FCF; conversion only when net income positive. Inputs are source-reported archive values, not separately audited original statements. Cutoff does not prove historical acquisition or availability. Missing tags require source-level taxonomy review rather than substitution. No new observations, resources, schedules, deployment or submissions.
