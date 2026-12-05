# N76 — Mining and industrial materials intelligence
Proposed integrated workstream, not a deployed standalone product. Maintain the existing 521-listing price recovery as P0. Start with Stockwatch Commodities and Energy industrial intelligence links, then decide whether a dedicated materials.nordl.dev is justified by real coverage and user approval.

## Data acquisition order
1. USGS MCS 2026 CC0, DOI 10.5066/P1WKQ63T: annual world production/reserves and US statistics, preserve source units, country groupings, estimation and withheld flags. Bounded official ScienceBase discovery pilot; candidate catalog and CSV header must be independently verified by actual acquisition.
2. USGS US mining/smelting/refining/recycling facilities CC0, DOI 10.5066/P1BUPUAM: publisher reports 800+ facilities; actual rows not acquired. Distinguish operating, planned, closed and unknown status.
3. Nordic mineral deposit data GTK/NGU/SGU with product-specific licence review, separate deposit from mine and processing asset. EU CRMA project designations, permits and project stages as separate facts. IEA scenarios with separate scenario identities and rights review. BGS specific mineral statistics require permission for onward provision/commercial use; no redistribution.
4. Join verified company/asset ownership from filings, operator disclosures and project registers. No inferred ownership or customer/supplier edge from shared country or commodity.

## Data model
Stable asset and commodity IDs; extraction/refining/recycling stage, country and public regional geography, unit, material basis, observation year, source revision, estimate status, rights, retrieved timestamp. Separate capacity, output, reserves, resources and project estimates. Store source hashes and observation provenance using existing archive architecture only after review. Missing is not zero. Avoid double-counting world aggregates, regional totals or by-product data.

## Visual and research workflows
- Materials dashboard: country output and capacity, mine vs refined supply, concentration, import dependencies, dated charts.
- Asset map: regional industrial context, operating/project/closed status; public data only. Do not expose sensitive operational details or infer company ownership.
- Company pages: sourced commodity exposure, operating regions, project events, capex and financial drivers.
- Energy: power-intensive smelting/refining, grid demand and water constraints, actual documented connections.
- Shipping: bulk commodity flows and freight exposure, not speculative shipment-to-company connections.
- Sentinel: sourced regulatory and sanctions evidence only; no guilt by association. Leivro: material and component dependencies with documented evidence.
- Initial materials copper, aluminium/bauxite, iron ore/steel, lithium, nickel, cobalt, graphite, rare earths, uranium, phosphate, potash, tungsten, tin, silicon. Separate each supply-chain stage and unit.
- Cross-platform reports: evidence-backed supply disruptions, concentration, capacity additions, permits, documented company exposure; hypotheses explicitly labelled. No price forecasts without model and uncertainty.

## Adjacent roadmap candidates
A. Industrial manufacturing capacity and equipment lead times (transformers, converters, cables, semiconductors).
B. Trade and logistics intelligence (HS codes, routes, port congestion, trade dependencies, tariffs).
C. Water, agriculture and fertilizer supply chains (drought, irrigation, crop production, fertilizer).
D. Construction and infrastructure project tracker (permitting, tenders, capacity, contractor evidence).
E. Recycling and circular-economy material flows (secondary materials, e-waste, scrap).
Prioritize mining and existing industrial/energy work; no simultaneous new domains or independent scheduled jobs without a reason. User requested discussion of ideas; additional standalone sites not approved.

## Acceptance
Actual source retrieval and schema checks; rights per product; coverage and freshness receipts; source-linked chart and map sample validation; no invented units or ownership. Reuse shared master-plan reporting and visual canaries. No deployment until actual source evidence, data tests and browser acceptance.
