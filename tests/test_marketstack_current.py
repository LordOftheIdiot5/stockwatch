import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import marketstack_current as m  # noqa: E402

NOW = datetime(2026, 12, 7, 22, 40, tzinfo=timezone.utc)
T = [{"listingId": "ref:XSWX:NESN", "mic": "XSWX", "symbol": "NESN.SW"},
     {"listingId": "grid:XTKS:6501", "mic": "XTKS", "symbol": "6501.T"}]


def bar(symbol, close=81.5, date="2026-12-04T00:00:00+0000", **kw):
    return {"symbol": symbol, "close": close, "date": date, "price_currency": "CHF", **kw}


class FakeBody:
    def __init__(self, raw): self.raw = raw
    def read(self, n): return self.raw[:n]
    def close(self): pass


class FakeClient:
    def __init__(self): self.objects = {}
    def put_object(self, Bucket, Key, Body, ContentType): self.objects[Key] = Body
    def get_object(self, Bucket, Key): return {"Body": FakeBody(self.objects[Key])}


class MarketstackCurrentTests(unittest.TestCase):
    def test_target_file_is_valid_and_within_one_request(self):
        recs = m.load_targets()
        self.assertTrue(0 < len(recs) <= 100)

    def test_exact_rows(self):
        rows = m.validate({"data": [bar("NESN.SW"), bar("6501.T", 3912, price_currency="JPY")]}, T, NOW)
        self.assertEqual([r["listingId"] for r in rows], ["grid:XTKS:6501", "ref:XSWX:NESN"])
        self.assertEqual(rows[1]["close"], "81.5")
        self.assertEqual(rows[1]["date"], "2026-12-04")

    def test_rejects_unknown_stale_future_bad_close_and_duplicates(self):
        payload = {"data": [bar("OTHER.SW"), bar("NESN.SW", date="2026-11-20T00:00:00+0000"),
                            bar("NESN.SW", date="2026-12-09T00:00:00+0000"), bar("6501.T", close=0),
                            bar("6501.T", close=float("nan"))]}
        self.assertEqual(m.validate(payload, T, NOW), [])
        dup = m.validate({"data": [bar("NESN.SW"), bar("NESN.SW", 99)]}, T, NOW)
        self.assertEqual(len(dup), 1)

    def test_provider_error_yields_nothing(self):
        self.assertEqual(m.validate({"error": {"code": "usage_limit_reached"}}, T, NOW), [])
        self.assertEqual(m.validate({"data": "x"}, T, NOW), [])

    def test_publish_only_from_main_and_never_empty(self):
        doc = m.snapshot(m.validate({"data": [bar("NESN.SW")]}, T, NOW), NOW)
        env = {"GITHUB_REF": "refs/heads/main", "GITHUB_EVENT_NAME": "schedule"}
        client = FakeClient()
        self.assertEqual(m.publish(doc, env, client)["rows"], 1)
        self.assertEqual(json.loads(client.objects[m.KEY])["source"], "Marketstack")
        with self.assertRaises(ValueError):
            m.publish(doc, {"GITHUB_REF": "refs/heads/feature", "GITHUB_EVENT_NAME": "schedule"}, client)
        with self.assertRaises(ValueError):
            m.publish(m.snapshot([], NOW), env, client)


if __name__ == "__main__":
    unittest.main()
