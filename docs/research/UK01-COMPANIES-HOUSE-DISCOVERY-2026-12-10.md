# UK01 — Companies House bulk financial catalogue, 2026-12-10

## Official source and rights

- GOV.UK guidance, updated 2026-12-03: https://www.gov.uk/guidance/companies-house-data-products
- Daily catalogue: https://download.companieshouse.gov.uk/en_accountsdata.html
- Monthly catalogue: https://download.companieshouse.gov.uk/en_monthlyaccountsdata.html
- Rights: https://www.gov.uk/government/publications/companies-house-accreditation-to-information-fair-traders-scheme/public-task-copyright-and-crown-copyright
- OGL v3: https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/

Official guidance says free bulk electronically filed accounts in XBRL, inline XBRL and packages, approximately 75% of roughly five million annual accounts. This estimates source potential, not unique company coverage or actual usable financial facts. Daily archives move to rolling seven-day retention on 2026-12-08. The previous monthly archive is available for seven days. Existing catalogue may show older links; no inference of live download availability. Free access does not establish blanket commercial redistribution rights; Crown copyright and third-party rights distinguished. Source-specific reuse review required before persistence/publication of actual filing contents.

## Observed catalogue and offline validation

Fetched daily and monthly catalogue metadata via extraction interface requesting freshness. Exact extracted links, no archive bytes downloaded. Observed monthly listing Accounts_Monthly_Data-November2026.zip, availability and size not confirmed. Applied exact committed adapter to the last 15 daily links returned by the extractor: 4 within conservative seven calendar dates (2026-12-04 through 2026-12-10 inclusive), 11 older links excluded. These counts are for the supplied sample, not full catalogue. No archive download confirmed.

- 2026-12-04: 88 MiB listed, https://download.companieshouse.gov.uk/Accounts_Bulk_Data-2026-12-04.zip
- 2026-12-05: 89.8 MiB listed, https://download.companieshouse.gov.uk/Accounts_Bulk_Data-2026-12-05.zip
- 2026-12-08: 137.3 MiB listed, https://download.companieshouse.gov.uk/Accounts_Bulk_Data-2026-12-08.zip
- 2026-12-09: 115.7 MiB listed, https://download.companieshouse.gov.uk/Accounts_Bulk_Data-2026-12-09.zip

Combined listed compressed size: 430.8 MiB. Source dates identify archive creation dates, not accounting period or precise filing timestamp. Prior workflow for FI01e was not complete at start of this checkpoint. Eleven synthetic isolated JS tests passed, source and tests read back exactly. Adapter only selects exact modern daily archive URL pattern and date window; monthly archives, legacy names and unfamiliar patterns excluded intentionally.

## Next gates

1. Confirm reuse basis for selected corporate financial facts; no personal data, full-text republication or inferred wrongdoing.
2. Bound download and ZIP processing offline; reject path traversal, symlinks, encryption, nested archives until reviewed, excessive member counts, expansion ratios and cumulative uncompressed size. Verify exact bytes, SHA-256, provenance, file type and identity.
3. Preserve original and revised member identity separately; require verified corporate registration and document-level taxonomy/context/unit/scale checks; never infer missing accounting facts.
4. Use CF-M05 existing migration gates before remote resource changes. No new scheduled acquisition or automatic archive downloads; no actual UK financial facts accepted.

Finnish taxonomy package and raw XML remain outstanding. No production changes or additional subscription approved.
