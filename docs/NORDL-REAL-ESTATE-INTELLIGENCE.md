# N77 — European city housing intelligence
User requested city house prices, especially Europe, on 2026-12-04. Proposed top-level Stockwatch Real Estate under Market Intelligence, after Materials. No separate domain. Reuse shared sidebar, light/dark theme, city explorer, chart components, source-health receipts and existing schedules. Do not mix house price levels with price indices.

## Initial city target (not verified coverage)
Nordics: Oslo, Bergen, Trondheim, Stavanger, Helsinki, Espoo, Tampere, Stockholm, Gothenburg, Malmö, Copenhagen, Aarhus. Wider Europe: London, Paris, Berlin, Munich, Hamburg, Amsterdam, Rotterdam, Brussels, Madrid, Barcelona, Lisbon, Porto, Dublin, Vienna, Warsaw, Kraków, Prague, Budapest, Rome, Milan, Zurich, Geneva, Tallinn, Riga, Vilnius, Athens. Expand only with actual geographic records.

## Source order
- Eurostat capital city annual HPI prc_hpi_cap_a: https://ec.europa.eu/eurostat/databrowser/view/prc_hpi_cap_a/default/table?lang=en . Annual 2025=100 index and annual changes for total/new/existing where available. Pilot must establish actual cities and observations; no national substitution. Attribution and exceptions https://ec.europa.eu/eurostat/help/copyright-notice .
- Finland StatFin 15iq monthly existing housing-company dwelling prices per m², index and sales; 13mu yearly postal areas. Source https://pxdata.stat.fi/PXWeb/pxweb/en/StatFin/StatFin__ashi/?tablelist=true . Preserve unencumbered prices, dwelling segment, sample and source geography. Rebase 2025=100 separately.
- Norway SSB 14310 quarterly municipality price/m² and sales, 14545 annual municipality, 07221 regional existing dwelling HPI. https://www.ssb.no/en/statbank1/table/14310/ ; 06035 and 06696 closed, no obsolete refresh. New usable-floor-area definition; don't silently splice old series.
- UK HPI official aggregates, London and local authorities, average prices GBP and sale volumes; https://www.gov.uk/government/publications/about-the-uk-house-price-index/about-the-uk-house-price-index . Separate from square metre values. Latest releases may be revised.
- Next source discovery France DVF/official city aggregates, Netherlands CBS/Kadaster, Portugal INE, Spain official ministry statistics, Germany official statistical offices, remaining Nordic/EU cities. Dataset-level rights and geographic comparability required before import. No commercial listings scraping or address-level owner data.

## Data contract
city ID, source geography code/type (municipality/metro/region/postcode), country, property segment (house/flat/new/existing), period, publication/revision date, metric kind (transaction price/m², median/mean total price, asking price, HPI and base year, volume, rent), currency, original unit, statistics definition, flags/sample, source URL/licence. Null is not zero. EUR conversions only with period-matched FX and original currency retained. Do not rank incompatible measures or treat a regional index as city prices.

## UX milestones
1. Europe city selector, comparable metric/date filters, city map with actual city-level data and clear source/geography, trend chart, source table, missing coverage.
2. Actual transaction prices per m², houses vs apartments and district coverage where supported; separate asking/rent if licensed.
3. Affordability (income/price, mortgage scenario, rent/price ratios only on comparable samples), construction permits and completions, interest rates.
4. Links to documented listed banks, residential REITs/property companies, builders and materials; no assumed company exposure from city presence.
5. Existing daily/weekly reports with housing release cadence, revisions and data health; no new paid service or independent cron.

Price recovery 521/521 remains P0. Materials data normalization and atlas development continue. Initial N77 pilot is read-only official acquisition; no local real estate page or data publication until schema/source acceptance.
