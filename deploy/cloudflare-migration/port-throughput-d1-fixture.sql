-- Isolated candidate only: NOT an authorized production migration.
CREATE TABLE nordl_port_archive_versions_v2 (
 content_sha TEXT PRIMARY KEY CHECK(length(content_sha)=64 AND content_sha NOT GLOB '*[^0-9a-f]*'),
 object_key TEXT NOT NULL UNIQUE CHECK(object_key='official-statistics/v2/worldbank-port-traffic/objects/'||content_sha||'.json'),
 dataset TEXT NOT NULL CHECK(dataset='worldbank-port-traffic'),
 byte_count INTEGER NOT NULL CHECK(byte_count BETWEEN 1 AND 1500000),
 observations INTEGER NOT NULL CHECK(observations BETWEEN 1 AND 330),
 series INTEGER NOT NULL CHECK(series BETWEEN 5 AND 15),
 through_date TEXT NOT NULL CHECK(length(through_date)=10),
 first_indexed_check TEXT NOT NULL CHECK(length(first_indexed_check)=24),
 response_sha TEXT NOT NULL CHECK(length(response_sha)=64 AND response_sha NOT GLOB '*[^0-9a-f]*'),
 source_url TEXT NOT NULL CHECK(source_url='https://data.worldbank.org/indicator/IS.SHP.GOOD.TU'),
 license TEXT NOT NULL CHECK(license='CC BY 4.0 — World Bank WDI / UNCTAD-origin indicator; attribution required')
);
CREATE INDEX nordl_port_versions_through_v2 ON nordl_port_archive_versions_v2(through_date,content_sha);
