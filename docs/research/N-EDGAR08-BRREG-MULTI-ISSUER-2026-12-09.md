# N-EDGAR08 — BRREG multi-issuer pilot checkpoint, 2026-12-09

Pinned adapter input commit d23d0431fae28e08e868fd89c38368cf8ed99a77; blob 3febc8cb8696c691ad8052b6e2c3b2c09923f5cd. Executed exact fetched normalizeNorwegianAccounts function in isolated JavaScript against five additional official corporate CSV responses. Identity confirmed via official registry https://virksomhet.brreg.no/nb/oppslag/enheter/{orgnr}. Prior Equinor receipt retained separately. No production collection or financial snapshot publication.

| Corporate entity | Orgnr | 2023 group/parent account IDs | 2024 group/parent IDs | 2025 group/parent IDs | Non-null mapped facts |
|---|---|---|---|---|---:|
| Norsk Hydro ASA | 914778271 | 4888215 / 4888213 | 6252083 / 6252081 | 6693878 / 6693876 | 42 |
| Yara International ASA | 986228608 | 5356583 / 5356581 | 6295791 / 6295789 | 7233240 / 7233238 | 42 |
| Telenor ASA | 982463718 | 5003573 / 5003571 | 6297991 / 6297989 | 7239080 / 7239078 | 42 |
| Orkla ASA | 910747711 | 4849003 / 4849001 | 5720905 / 5720903 | 7231832 / 7231830 | 42 |
| Kongsberg Gruppen ASA | 943753709 | 5356835 / 5356833 | 6311621 / 6311619 | 7216842 / 7216840 | 42 |

All five returned six account records, seven non-null mapped facts per account. New 30 accounts / 210 facts; cumulative with prior Equinor pilot 36 accounts / 252 facts across six companies. Source URLs https://data.brreg.no/regnskapsregisteret/regnskap/{orgnr}/csv and per-account https://data.brreg.no/regnskapsregisteret/regnskap/{orgnr}/{accountId}. All 2023–2025 calendar-year end dates. Scope and currency preserved, including source-supplied differences across years. Such differences are not evidence of a change in underlying reporting policy or of wrongdoing. No financial growth comparisons across unverified scopes/currencies/standards, no normalization to another currency, no inferred filing dates. Original annual reports needed for accounting equivalence and source corrections.

NO02 25-company target remains incomplete (6/25 cumulatively). No complete financial snapshot persisted; only receipt and IDs. This is structural acquisition validation, not verification of accuracy against original statements. No automatic cross-company joining, real transaction reconciliation or person-level collection. No new schedule, storage, production or subscription. Native Node and integrated acceptance still outstanding.
