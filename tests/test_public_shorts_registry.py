"""Short positions: directory listings are matched on checked ISINs, never on names."""
from __future__ import annotations
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
import open_data as o
import sources

# The seven companies with an open position on 24 December 2026 that the site left out.
MISSING = {"NO0010856511": "NORBIT ASA", "NO0010743545": "KID ASA",
           "NO0003067902": "HEXAGON COMPOSITES ASA", "NO0003079709": "KITRON ASA",
           "NO0010735343": "EUROPRIS ASA", "NO0010716582": "AKER SOLUTIONS ASA",
           "NO0012555459": "ENDUR ASA"}


def event(day, percent, *holders):
    return {"date": day+"T00:00:00", "shortPercent": percent, "activePositions": [
        {"date": d+"T00:00:00", "shortPercent": p, "positionHolder": h} for h, p, d in holders]}


def instrument(isin, *events):
    return {"isin": isin, "issuerName": "NAME IN REGISTER", "events": list(events)}


class PublicShortsTests(unittest.TestCase):
    def shorts(self, payload, root=ROOT):
        with mock.patch.object(o, "fetch_json", return_value=payload):
            return o.public_shorts(root)

    def test_the_seven_missing_companies_are_matched_with_the_real_files(self):
        payload = [instrument(i, event("2026-12-07", 0.84, ("FUND", 0.84, "2026-12-07"))) for i in MISSING]
        rows = self.shorts(payload)["matchedByVerifiedIsin"]
        self.assertEqual({r["isin"]: r["name"] for r in rows}, MISSING)
        self.assertTrue(all(r["listingId"].startswith("registry:XOSL:") for r in rows))

    def test_row_has_the_dates_of_the_total_and_of_the_largest_position(self):
        row = self.shorts([instrument("NO0010743545",
            event("2026-12-11", 1.31, ("SMALL", 0.51, "2026-05-19"), ("BIG", 0.8, "2026-12-10")),
            event("2026-11-20", 1.3, ("BIG", 0.79, "2026-11-20")))])["matchedByVerifiedIsin"][0]
        self.assertEqual({k: row[k] for k in ("percent", "previous", "date", "holders", "largest",
                                              "largestPercent", "largestDate")},
                         {"percent": 1.31, "previous": 1.3, "date": "2026-12-11", "holders": 2,
                          "largest": "BIG", "largestPercent": 0.8, "largestDate": "2026-12-10"})

    def test_unverified_isin_is_never_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"data").mkdir()
            (root/"data/issuer-identities.json").write_text(json.dumps({"entities": [
                {"ticker": "AAA.OL", "name": "Aaa", "isin": "NO0000000001"}, {"ticker": "B.OL", "isin": None}]}))
            (root/"data/registry-isin-v1.json").write_text(json.dumps({"records": [
                {"listingId": "registry:XOSL:C", "registryName": "C", "isin": "NO0000000002", "status": "unresolved"},
                {"listingId": "registry:XOSL:A", "registryName": "A", "isin": "NO0000000001", "status": "verified"}]}))
            rows = self.shorts([instrument("NO0000000001", event("2026-12-01", 0.6)),
                                instrument("NO0000000002", event("2026-12-01", 0.7)),
                                instrument("NO0000000003", event("2026-12-01", 0.8))], root)["matchedByVerifiedIsin"]
        self.assertEqual([r["listingId"] for r in rows], ["AAA.OL"])  # the followed listing wins

    def test_zero_is_kept_and_an_event_without_a_number_is_skipped(self):
        rows = self.shorts([instrument("NO0010215684", event("2026-11-13", 0.53), event("2026-11-19", 0)),
                            instrument("NO0010743545", event("2026-11-20", None))])["matchedByVerifiedIsin"]
        self.assertEqual([(r["percent"], r["previous"], r["holders"]) for r in rows], [(0, 0.53, 0)])

    def test_hourly_scan_keeps_the_same_dates(self):
        payload = [instrument("NO0000000009", event("2026-12-11", 0.8, ("BIG", 0.8, "2026-12-10")))]
        with mock.patch.object(sources, "_get", return_value=json.dumps(payload).encode()):
            entry = next(iter(sources.short_positions().values()))
        self.assertEqual((entry["date"], entry["largestDate"]), ("2026-12-11", "2026-12-10"))


if __name__ == "__main__":
    unittest.main()
