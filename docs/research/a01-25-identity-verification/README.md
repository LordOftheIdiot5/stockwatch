# A01-25 final handoff — 2026-12-11

Status: research delivered for independent review; admission, publication and execution held. Base `bd6cd1d4a50aadce70bb2640c03e779fc3085e5b`; branch research/a01-25-identity-verification. Main observed 2f3c47f11f2cdd69401413bc82fe159a3d2b0600, 500 registry + 21 grid listings unchanged. No production writes, subscriptions, spending, activation, workflow dispatch or cross-site data transfer.

## Exact evidence
- [Identity verification](identity-verification.json): commit 7e06f61e47fb1063a4c06420bee8aab69511a052, blob a04f2c2da6e5a65454c7aadf98f9b3ed8033cb62; 14 reviews, 30 records, 5 enrichment preconditions, 182 capability assessments. All held.
- [Commercial/history overlay](commercial-history-overlay.json): commit 5b3b5cdd8f96e43f37d3d6239feb58b5b92e9c84, blob 10df68ad4aea060e589d9aa5e16e043e716d0b89; 14 sources, 53 observations, 3 historical tariff rows, 11 partnership records, 27 commercial observations, 4 events, 5 findings.
- Prior A01-24 identity dossier must be superseded for LNZA. Reject US5128073062 (Lam Research), corrected candidate US51655R2004 from post-split CUSIP 51655R200; Delaware registration unresolved. Same-record matching regression required; checksum alone insufficient.
- AF legal entity remains AIR FRANCE - KLM (SIREN 552043002); Aravel Group dated brand alias, name vote 2027-04-14, not effective rename. World Fuel operating brand of World Kinect; no duplicate entity.

## Identity and rights blockers
Five existing enrichments (EUZ.DE, IBAB.BR, ref:XHEL:NESTE, EKTA-B.ST, ref:XPAR:TTE) preserve listing IDs, price flags, histories and sector assignments. All need independent signed review. AF/WKC/Euglena strongest new corroboration; ENI Milan MTAA segment confirmed but operating MIC mapping held; JBLU historical Delaware identifier corroboration not live status; DAR/VLO direct Delaware verification and LNZA registration unresolved; Enilive dated ownership and issuer legal notice, direct Italian extract outstanding. Some legal/venue/share-class evidence is indexed or prior pinned, not freshly authenticated. No original source-byte hashes; PDF visual calls unsuccessful. Direct GLEIF API unavailable; CC0 applies only to actual GLEIF records, not third-party pages. SEC filing reuse terms are not market-data authorization. All 182 capabilities require individual review or remain blocked/not applicable; no permissions inferred.

## Historical and commercial evidence
- 60/60 earlier German freight cells re-read and equal (not new rows). Request lead approval of exact prior A01-24 packet separately.
- 40 Denmark 2016–25 transport observations, 8 Finland 2024–25 rail observations, 5 England hospital observations. 3 February 2026 UK Rybelsus tariff entries held (visual/source review; not current retail). No complete six-country series or non-UK dated medicine prices.
- 11 government-reported hospital construction partnerships, not verified individual signed instruments, equipment awards, delivered projects or contract amounts.
- WKC aviation segment 9M25→26 revenue +45%, volume −2.8%, average fuel price +52%, operating income +17.1%; no SAF-specific attribution. Neste–United extension issuer-reported delivery stages; group SAF capability 1.5m tonnes/year, target 2.2m in 2027, no contract amount or verified actual incremental volume. EZ Jintan 50:50 JV site opening and installed cyclotron, planned Ge-68 early 2027, Ac-225 phase 2, no actual output/permit established.
- Proposed exact approval: 38 statistical observations (30 DK + 8 FI) and 11 partnership rows = 49 new candidates. Remaining observations, all tariffs and commercial data held. No new approval granted. No automated comparisons.
- Prior approved 47 preserved: approval blob 2416a87eb3860c3bdb6512c223121f7765646d58, historical source blob ffe1066478b95e7ba1b53b304a0e19b36e7f41ac; 47 exact IDs present. Earlier approval conditions and prior 53+21 not widened.

## Coordination
A02/A03 correction and review handoff posted under PR #534 comment 7625639148. Use both overlays, reject old LNZA dossier and add same-record regression; maintain existing enrichments as updates not admissions. A02 independently review identity/capability manifests and test exact enrichment preconditions; A03 review only exact approved public projections after lead decision. Sentinel: request lead confirmation of exact nonrestricted approved row/field/source manifest, authorized recipient scope/channel, and A02 shared signed consumer contract. No Sentinel transfer or restricted investigation collection; do not share held evidence or widen endpoint access. No public release requested for these held rows.

## Verification
Identity direct JS 13/13; commercial direct JS 12/12; additional GitHub readback 9/9. Total 34 direct checks, not native CI or signed source verification. Readback checks:
- PASS identity exact blob
- PASS commercial exact blob
- PASS approval and historical blobs intact
- PASS all 47 exact approved IDs present
- PASS 60 German values readback equal prior
- PASS 49 proposal IDs resolve
- PASS all new data authority flags false
- PASS no cross-site transfer
- PASS no duplicate new data IDs

Final commit SHA is recorded in PR #534 after this file is committed (cannot self-pin a commit).