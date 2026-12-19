# FI01 — PRH financial source discovery, 2026-12-09

## Source rights and scope
- Official documentation: https://avoindata.prh.fi/en/info/swagger-ui
- Financial API documentation: https://avoindata.prh.fi/en/xbrl/swagger-ui
- PRH launch announcement: https://www.prh.fi/en/presentation_and_duties/uutislistaus/announcements/2025/open-data-digital-financial-statements-22.4.2025.html
- Open-data terms: CC BY 4.0, identify original source, do not imply official endorsement or imitate PRH identity. Daily source updates.
- Only structured iXBRL submissions are covered; the April 2025 announcement's approximately 5% is historical, not a measured current coverage rate.
- Public retrieval API differs from the authenticated submission API. No submission integration or paid service.

## Actual read-only probes
- GET https://avoindata.prh.fi/opendata-xbrl-api/v3/all_financial_statements?registeredDateStart=2026-12-01&registeredDateEnd=2026-12-01 returned a JSON payload with totalResults 56 and financials rows containing businessId, financialDate, registrationDate. This is filing registration metadata, not normalized accounting observations.
- GET /financials?businessId=0112038-9 returned totalResults 0, financials []. Do not interpret as no financial statements exist.
- GET /financial for a discovered limited-company sample and the matching public YTJ company lookup returned data. The retrieval layer flattened the XBRL into text, removing concept names and context associations; no usable accounting facts accepted. No raw person data or individual financial records retained.
- No HTTP-level status/headers or original response bytes preserved by this probe. Direct web retrieval failed; alternate retrieval produced the above extracted responses.

## Next gates
1. Obtain official OpenAPI and SBR taxonomy, version pin and licence verification: https://www.avoindata.fi/data/en_GB/dataset/sbr-taksonomia-osakeyhtioiden-ja-saatioiden-paivitykset
2. Preserve raw XML with a bounded, read-only acquisition method; disable external entities, network resolution and DTD processing. Validate source, identity, unit, context, dimensional scope, decimal precision, and period.
3. Test registration pagination, duplicate tuples, invalid Finnish business-ID checksums, empty results and rate-limit backoff. Do not equate registration counts to company coverage or accounting facts.
4. Corporate form allowlist; no person-level collection. Archive only source-qualified corporate financial values with attribution and independently checked taxonomy concepts.
5. Use existing Cloudflare migration gates; no new scheduled acquisition, storage, production publication or resource spend approved here.

FI01 discovery connectivity verified; financial extraction and taxonomy acceptance BLOCKED. No new normalized Finnish financial observations.
