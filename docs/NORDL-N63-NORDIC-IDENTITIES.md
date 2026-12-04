# N63: six previously unmapped Nordic listings (2026-12-04)

Official issuer/exchange share evidence; fixed references only. The existing stable inventory IDs and universe are retained; FIGIs are not independently revalidated. These are identity mappings, not observations. Existing source eligibility, currency, venue, condition, date, and ambiguity rules remain unchanged. No subscription or redistribution rights extension.

- `ref:XHEL:STE A` — STEAV, FI0009005953, XHEL, EUR: Stora Enso A; Helsinki trading code STEAV, stable historical inventory ID retained. [Evidence](https://www.storaenso.com/en/investors/governance/insiders/instructions-for-insiders).
- `registry:XHEL:BBG000BVTW60` — METSA, FI0009000640, XHEL, EUR: Metsä Board A; distinct from B. [Evidence](https://www.metsagroup.com/metsaboard/investors/shareholders/share-conversion/).
- `registry:XHEL:BBG006X0TY67` — SSABAH, SE0000171100, XHEL, EUR: SSAB A secondary Helsinki listing; EUR, not Stockholm SEK. [Evidence](https://www.ssab.com/-/media/files/company/investors/annual-reports/2025/ssab-annual-report-2025.pdf#page=186).
- `registry:XHEL:BBG003569DH8` — SOSI1, SE0001057910, XHEL, EUR: Sotkamo Silver Helsinki secondary listing. [Evidence](https://www.silver.fi/fi/sijoittajat/lehdistotiedotteet-2/newsfeed?postid=80754ebd-99e1-4172-9fdb-9182858a7ef8).
- `registry:XSTO:BBG00K665G31` — CIBUS, SE0010832204, XSTO, SEK: Cibus issuer-name correction, Stockholm. [Evidence](https://view.news.eu.nasdaq.com/view?id=b4f0e0278d3d7c672994fde2e1fd26fd3&lang=en&src=notices).
- `registry:XCSE:BBG000C7VJK2` — AAB, DK0060868966, XCSE, DKK: Aalborg Boldspilklub Copenhagen ordinary shares. [Evidence](https://view.news.eu.nasdaq.com/view?id=bc60aefeed2a188acca6576bec68d4578&lang=en).

Both Cboe and Aquis must run against the actual files and Worker tests must pass before activation. Existing coverage is not incremented based on mappings alone.

## N64 — remaining unmapped Nordic identity

UIE Plc `registry:XCSE:BBG000BQYT35` — UIE, MT0002400118, XCSE, DKK. Official issuer [share information](https://uie.dk/share-information) confirms single share class, Nasdaq Copenhagen and ISIN. [Nasdaq name and ISIN change notice](https://view.news.eu.nasdaq.com/view?id=b6a90eb66adaccdd75a3fbca9d7a6a086&lang=en) confirms effective 16 May 2022. No quote, primary MIC change or FIGI revalidation. Source tests and runtime receipt must pass; mapping alone does not count as a price.
