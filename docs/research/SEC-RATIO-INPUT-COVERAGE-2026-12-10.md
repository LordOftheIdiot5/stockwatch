# SEC ratio input coverage diagnostic — 2026-12-10

Pinned exact implementation and data head: 8c15305ab99c1783ebab841d006f0cd9ba0098e6. Four disjoint batches of 14 issuers processed using the fetched normalizer, annual ratio engine and diagnostic in isolated JS, retaining module boundaries in the harness. 56/56 issuers, zero processing exceptions, 324 annual periods, no period blocked, one issuer without an eligible period. Twelve isolated fixture tests passed; initial harness concatenation failed due to duplicate module-local identifier and was corrected using separate module scopes. Native CI remains outstanding at authoring.

| Input | Selected single | Other retained annual filing | Not retained for exact period | Multiple equal values | Multiple different values |
|---|---:|---:|---:|---:|---:|
| Revenue |248|0|18|22|36|
| Operating income |255|4|65|0|0|
| Net income |308|2|14|0|0|
| Operating cash |319|1|4|0|0|
| Capex |225|2|97|0|0|
| Assets |165|156|3|0|0|
| Liabilities |88|164|72|0|0|
| Stockholders equity |177|109|38|0|0|
| Total |1785|438|311|22|36|

Total 2592 input slots. No incompatible-period or unsupported-precision slots in this run. Latest eligible period across 55 issuers: revenue single 43, equal 3, different 6, absent 3; operating income 43 single/12 absent; net income 52/3; operating cash 55/0; capex 38/17; assets 55/0; liabilities 44/11; equity 49/6. No latest-period other-filing slots.

429 of 438 alternative-filing slots concern assets, liabilities or equity. This identifies an opportunity to evaluate a separate complete same-accession balance-sheet selector, NOT permission to combine facts from different filings. Alternative-filing input counts do not quantify recoverable ratio calculations. Equal revenue values are not evidence of semantic equivalence. Missing means not retained within the examined annual-form exact-period scope, not missing from an original filing or the entire archive. No facts or ratios changed, no new acquisition. BRREG liabilities remain gated; no production, schedule, deployment, spending or merge.

Next: compare same-accession balance-sheet pair availability, preserving historical cutoff and latest-versus-earlier filing vintage disclosure; review revenue concept definitions in original reports before any mapping. A new corpus diagnostic regression test is included for native execution, not yet accepted. Parallel BRREG provenance commit preserved by appending on its exact head; no overlapping files.
