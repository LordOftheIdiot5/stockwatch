# SIX Swiss Exchange — end-of-day source activation (N59g)

Status: proposed; confirmation letter not submitted, collection/publication not activated. Reviewed 2026-12-04.

## Source and five recovery targets

Official closing prices: https://www.six-group.com/en/market-data/shares/closing-prices.html
Historical downloads: https://www.six-group.com/en/market-data/statistics/historical-prices.html
Data Services and letter: https://www.six-group.com/en/market-data/data-services.html
Confirmation form (Adobe Reader-compatible): https://www.six-group.com/dam/download/market-data/exfeed/agreements-mdla/letter-of-confirmation_download.pdf
SIX Exfeed price list 01.04.2026, page 5: https://www.six-group.com/dam/download/market-data/exfeed/price-lists/six-exfeed-mdla-pricelist-april-2026.pdf

The price list specifically exempts EOD closing prices from redistribution fees and a market data licensing agreement, subject to providing a confirmation letter. That provision alone does not establish a general non-display or historical retention permission. Request the exact automated delivery, display, attribution, and internal research scope in writing. The public closing-price page fetched successfully but did not expose the dynamically rendered table to the static readback, so schema and acquisition are not established.

| Stable listing ID | Security | ISIN | MIC |
|---|---|---|---|
| ref:XSWX:NESN | Nestlé | CH0038863350 | XSWX |
| ref:XSWX:ROP | Roche participation certificate | CH1499059983 | XSWX |
| ref:XSWX:NOVN | Novartis | CH0012005267 | XSWX |
| ref:XSWX:UBSG | UBS | CH0244767585 | XSWX |
| grid:XSWX:RSGN | R&S Group Holding | CH1107979838 | XSWX |

Identity list from current Stockwatch inventory; confirm exact current share class against official records before activation. Do not equate another Roche security with the requested participation certificate.

## Unsent request

To: exfeed.admin@six-group.com
Subject: SIX official end-of-day closing prices — Letter of Confirmation / Nordl Stockwatch

Hello SIX Exfeed team,

We operate a free-to-access business and market intelligence research website at https://stocks.nordl.dev/. We would like to display official end-of-day closing prices for a small set of SIX Swiss Exchange listed securities, with the original trading date, CHF currency and source attribution. We do not need intraday prices, full trade files, order book data or a raw price-data export.

We found the EOD closing-price provision on page 5 of your 1 April 2026 price list and the Letter of Confirmation on your Data Services page. Could you please confirm how to complete and submit the letter and the recommended machine-readable daily source, including permitted automated retrieval cadence, corrections, attribution and any applicable conditions?

Our initial list consists of Nestlé, Novartis, Roche participation certificates, UBS and R&S Group Holding. We would also like to clarify whether retaining prior official closing observations privately for internal business intelligence research, and later displaying historical closing observations or derived research, is covered by the same scope or needs separate authorization. We will not assume those additional rights from the EOD display provision.

Thank you for your guidance.

Nordl / Stockwatch

## Acceptance and activation

- Review and submit the official form with the correct legal identity; no automatic signature or external message sent.
- Obtain provider response for requested usage, no fees or paid service accepted without owner approval.
- Test fixed official machine-readable source, validate exact ISIN/MIC/currency, trading date, closing-price field, correction sequence and bounds.
- Add source only within confirmed scope; publish current closing price with original source date, retain old observations only if permitted.
- Verify five targets in the live expanded denominator and the source-specific display. Do not count unverified rows or infer comparable returns.
