# Nordl One dynamic company widgets

## Requirements
All admitted listed and unlisted companies must be selectable. The signed registry and reviewed company directory are the authoritative catalogue; no hard-coded company count or manually maintained duplicate list. New admissions appear automatically in the main catalogue and in a New view for 30 days from verified admission date. Missing dates remain unknown. Pending candidates are not public admissions.

## Architecture
Reuse the existing account Worker, D1 preferences, widget renderer and Stockwatch feeds. Discover available widget capabilities per company from source-backed data. Every company has a profile, news, briefing and intelligence-map entry point; unavailable content is explicitly labelled, never fabricated. Listed securities additionally support eligible current quotes and separate historical charts. Unlisted companies must not display invented quotes.

Saved company selections use the reviewed selectionAliases contract. Historical security queries never use company aliases. Preserve existing layout, style, position and unrelated preferences. No bulk account rewrite.

## Delivery
V01 dynamic catalogue and identity resolver; V02 search, sector filters and New view; V03 reusable widget descriptors; V04 source adapters; V05 account persistence; V06 news, briefing and intelligence maps; V07 automatic admission refresh; V08 offline and restricted account acceptance; V09 approved release.

## Acceptance
Test every admitted company in each registry generation, new admission, pause, missing data, duplicate ID, corporate action, expired New label and unchanged saved layout. Counts must be derived from the catalogue. No additional database, collector, paid service or production deployment without approval.

See CORPORATE-ACTION-SELECTION-CONTRACT.md for security identity separation.
