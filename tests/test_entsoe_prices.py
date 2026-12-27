import json
import sys
import tempfile
import unittest
import urllib.error
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import entsoe_open as base  # noqa: E402
import entsoe_prices as ep  # noqa: E402

UTC = timezone.utc
MORNING = datetime(2026, 12, 24, 5, 0, tzinfo=UTC)
AFTERNOON = datetime(2026, 12, 24, 13, 0, tzinfo=UTC)


def xml(eic, days, minutes=60, price=50.0, drop=None, seq=None):
    """One A44 answer with a full TimeSeries per day; drop leaves out that position."""
    out = ""
    for n, d in enumerate(days):
        a, b = ep.bounds(d, next((z for z, e in ep.ZONES.items() if e == eic), None))
        count = int((b - a).total_seconds() // (minutes * 60))
        pts = "".join(f"<Point><position>{i}</position><price.amount>{price + n * 100 + i}</price.amount></Point>"
                      for i in range(1, count + 1) if i != drop)
        s = f"<classificationSequence_AttributeInstanceComponent.position>{seq}</classificationSequence_AttributeInstanceComponent.position>" if seq else ""
        out += (f"<TimeSeries>{s}<in_Domain.mRID>{eic}</in_Domain.mRID><out_Domain.mRID>{eic}</out_Domain.mRID>"
                f"<currency_Unit.name>EUR</currency_Unit.name><price_Measure_Unit.name>MWH</price_Measure_Unit.name>"
                f"<curveType>A01</curveType><Period><timeInterval><start>{a:%Y-%m-%dT%H:%MZ}</start>"
                f"<end>{b:%Y-%m-%dT%H:%MZ}</end></timeInterval><resolution>PT{minutes}M</resolution>{pts}</Period></TimeSeries>")
    return f"<Publication_MarketDocument><type>A44</type>{out}</Publication_MarketDocument>".encode()


class Reader:
    def __init__(self, days, fail=None, **kw):
        self.days, self.fail, self.kw, self.asked = days, fail or {}, kw, []

    def __call__(self, params, token, start, end):
        eic = params["in_Domain"]
        self.asked.append(eic)
        if eic in self.fail:
            raise self.fail[eic]
        assert timedelta(days=1) <= end - start <= timedelta(days=8), "entsoe_open.read refuses other windows"
        return xml(eic, self.days, **self.kw)


TODAY, TOMORROW = date(2026, 12, 24), date(2026, 12, 25)


class Prices(unittest.TestCase):
    def collect(self, now, reader, previous=None):
        return ep.collect("token", now, reader, clock=lambda: 0, previous=previous, workers=1)

    def test_zones_have_their_own_codes(self):
        self.assertEqual(len(set(ep.ZONES.values())), len(ep.ZONES))
        self.assertTrue({"FR", "PT", "EE", "CZ", "GR", "IT-North", "IT-Sicily", "DE-LU"} <= set(ep.ZONES))
        self.assertFalse({"IT", "BA", "NO1"} & set(ep.ZONES))

    def test_kosovo_and_cyprus(self):
        self.assertEqual((ep.ZONES["XK"], ep.ZONES["CY"]), ("10Y1001C--00100H", "10YCY-1001A0003J"))
        doc = self.collect(MORNING, Reader([TODAY], minutes=30))
        cy, xk = doc["zones"]["CY"], doc["zones"]["XK"]
        day = cy["days"]["2026-12-24"]
        # Midnight in Nicosia is an hour before midnight in Brussels.
        self.assertEqual((day["startUtc"], day["resolutionMinutes"], len(day["prices"])), ("2026-12-23T22:00:00Z", 30, 48))
        self.assertEqual(xk["days"]["2026-12-24"]["startUtc"], "2026-12-23T23:00:00Z")
        self.assertEqual(cy["marketTimezone"], "Asia/Nicosia")
        self.assertNotIn("marketTimezone", xk)
        # The day that changes the clock, and a Cyprus day with a hole in it.
        a, b = ep.bounds(date(2026, 3, 29), "CY")
        self.assertEqual((a.isoformat(), b - a), ("2026-03-28T22:00:00+00:00", timedelta(hours=23)))
        doc = self.collect(MORNING, Reader([TODAY], minutes=30, drop=7))
        self.assertEqual((doc["zones"]["CY"]["status"], doc["zones"]["CY"]["days"]), ("incomplete", {}))

    def test_tomorrow_is_asked_only_after_publication_and_then_never_again(self):
        self.assertEqual(ep.wanted(MORNING), [TODAY])
        self.assertEqual(ep.wanted(AFTERNOON), [TODAY, TOMORROW])
        first = self.collect(MORNING, Reader([TODAY]))
        self.assertEqual({z["status"] for z in first["zones"].values()}, {"ok"})
        self.assertFalse(ep.due(first, MORNING))
        self.assertTrue(ep.due(first, AFTERNOON))
        r = Reader([TODAY, TOMORROW])
        second = self.collect(AFTERNOON, r, first)
        self.assertEqual(len(r.asked), len(ep.ZONES))
        self.assertEqual(sorted(second["zones"]["FR"]["days"]), ["2026-12-24", "2026-12-25"])
        r = Reader([TODAY, TOMORROW])
        self.collect(AFTERNOON + timedelta(hours=1), r, second)
        self.assertEqual(r.asked, [])
        # Midnight in Brussels: yesterday goes, and the day fetched the afternoon before is today's. No request.
        r = Reader([])
        third = self.collect(datetime(2026, 12, 24, 23, 5, tzinfo=UTC), r, second)
        self.assertEqual(r.asked, [])
        self.assertEqual(list(third["zones"]["FR"]["days"]), ["2026-12-25"])

    def test_not_published_yet_keeps_today(self):
        doc = self.collect(AFTERNOON, Reader([TODAY]))
        self.assertEqual((doc["zones"]["FR"]["status"], doc["zones"]["FR"]["missing"]), ("incomplete", ["2026-12-25"]))
        self.assertEqual(list(doc["zones"]["FR"]["days"]), ["2026-12-24"])

    def test_a_day_with_a_gap_is_not_kept(self):
        doc = self.collect(MORNING, Reader([TODAY], drop=7))
        self.assertEqual(doc["zones"]["FR"]["days"], {})
        self.assertEqual(doc["zones"]["FR"]["status"], "incomplete")

    def test_clock_change_days(self):
        for day, hours in ((date(2026, 3, 29), 23), (date(2026, 10, 25), 25)):
            now = ep.bounds(day)[0] + timedelta(hours=5)
            for minutes in (15, 60):
                d = self.collect(now, Reader([day], minutes=minutes))["zones"]["FR"]["days"][day.isoformat()]
                self.assertEqual(len(d["prices"]), hours * 60 // minutes)

    def test_one_failing_zone_does_not_touch_the_others_and_keeps_its_days(self):
        first = self.collect(MORNING, Reader([TODAY]))
        fr = ep.ZONES["FR"]
        doc = self.collect(AFTERNOON, Reader([TODAY, TOMORROW], {fr: TimeoutError()}), first)
        self.assertEqual((doc["zones"]["FR"]["status"], doc["zones"]["FR"]["reason"]), ("unavailable", "TimeoutError"))
        self.assertEqual(list(doc["zones"]["FR"]["days"]), ["2026-12-24"])
        self.assertEqual(len(doc["zones"]["ES"]["days"]), 2)

    def test_provider_limit_stops_the_run(self):
        first = next(iter(ep.ZONES.values()))
        r = Reader([TODAY], {first: urllib.error.HTTPError("u", 429, "x", {}, None)})
        doc = self.collect(MORNING, r)
        self.assertEqual(r.asked, [first])
        self.assertEqual(sum(z["status"] == "skipped_provider_limit" for z in doc["zones"].values()), len(ep.ZONES) - 1)

    def test_second_auction_is_ignored(self):
        self.assertEqual(self.collect(MORNING, Reader([TODAY], seq=2))["zones"]["AT"]["days"], {})

    def test_an_empty_run_never_replaces_the_file_and_the_token_stays_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data/dataset-catalog.json").write_text('{"datasets":[]}')
            (root / ep.PATH).write_text('{"zones":{}}')
            import os
            from unittest import mock
            with mock.patch.dict(os.environ, {"STOCKWATCH_ENTSOE_TOKEN": "very-secret"}):
                def nothing(*a):
                    raise base.NoData()
                with self.assertRaises(SystemExit):
                    ep.build(root, now=MORNING, reader=nothing)
                self.assertEqual((root / ep.PATH).read_text(), '{"zones":{}}')
                ep.build(root, now=MORNING, reader=Reader([TODAY]))
            text = (root / ep.PATH).read_text()
            self.assertNotIn("very-secret", text)
            self.assertIn("19 Dec 2026", json.loads(text)["rights"])
            self.assertEqual(json.loads((root / "data/dataset-catalog.json").read_text())["datasets"][0]["path"], ep.PATH)


if __name__ == "__main__":
    unittest.main()
