import io
import json
import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import marketstack_current as m  # noqa: E402

NOW = datetime(2026, 12, 7, 22, 50, tzinfo=timezone.utc)
ENV = {"STOCKWATCH_MARKETSTACK_API_KEY": "k", "GITHUB_REF": "refs/heads/main", "GITHUB_EVENT_NAME": "schedule", m.REVIEW_ENV:"2026-12-07T22:49:00Z"}
T = [{"listingId": "ref:XSWX:NESN", "mic": "XSWX", "symbol": "NESN.SW"},
     {"listingId": "grid:XTKS:6501", "mic": "XTKS", "symbol": "6501.T"}]


def bar(symbol, close=81.5, date="2026-12-04T00:00:00+0000", **kw):
    return {"symbol": symbol, "close": close, "date": date, "price_currency": "CHF", **kw}


class FakeBody:
    def __init__(self, raw): self.raw = raw
    def read(self, n): return self.raw[:n]
    def close(self): pass


class MissingObject(Exception):
    response={"ResponseMetadata":{"HTTPStatusCode":404}}


class FakeClient:
    def __init__(self, stored=None):
        self.objects = {} if stored is None else {m.KEY: json.dumps(stored).encode()}
    def put_object(self, Bucket, Key, Body, ContentType): self.objects[Key] = Body
    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise MissingObject(Key)
        return {"Body": FakeBody(self.objects[Key])}


class MarketstackRotationTests(unittest.TestCase):
    def setUp(self):
        self.real_load = m.load_targets
        m.load_targets = lambda path=None: list(T)

    def tearDown(self):
        m.load_targets = self.real_load

    def test_readiness_is_read_only_and_sanitized(self):
        class Missing(Exception):
            response={"ResponseMetadata":{"HTTPStatusCode":404}}
        class Unavailable:
            def get_object(self,**kw):raise Missing("secret URL")
        missing=m.readiness(ENV,Unavailable())
        self.assertEqual(missing["status"],"snapshot_missing")
        self.assertTrue(missing["keyConfigured"])
        self.assertFalse(missing["providerContacted"])
        self.assertFalse(missing["storageWritten"])
        self.assertNotIn("secret",json.dumps(missing))
        self.assertEqual(m.readiness(ENV,FakeClient())["status"],"snapshot_missing")
        self.assertEqual(m.readiness(ENV,FakeClient({"rows":[]}))["status"],"snapshot_invalid")
        doc=m.snapshot([{"listingId":"test","close":"123.45"}],datetime(2026,12,1,tzinfo=timezone.utc),{"month":"2026-12","symbols":4})
        client=FakeClient(doc);before=dict(client.objects)
        out=m.readiness({**ENV,"STOCKWATCH_MARKETSTACK_API_KEY":""},client)
        self.assertEqual(out["status"],"snapshot_available")
        self.assertFalse(out["keyConfigured"])
        self.assertEqual(out["rows"],1)
        self.assertNotIn("123.45",json.dumps(out))
        self.assertEqual(client.objects,before)
        self.assertEqual(m.readiness({**ENV,"GITHUB_REF":"refs/heads/test"},None)["status"],"untrusted_ref")

    def test_target_file_is_valid(self):
        recs = self.real_load()
        self.assertTrue(0 < len(recs) <= 100)
        self.assertLessEqual(22 * m.PER_RUN, m.MONTHLY_CAP)

    def test_choose_missing_first_then_oldest(self):
        stored = [{"listingId": "ref:XSWX:NESN", "date": "2026-11-20"}]
        self.assertEqual([t["listingId"] for t in m.choose(T, stored, 1)], ["grid:XTKS:6501"])
        stored.append({"listingId": "grid:XTKS:6501", "date": "2026-12-01"})
        self.assertEqual([t["listingId"] for t in m.choose(T, stored, 1)], ["ref:XSWX:NESN"])

    def test_validate_rejects_unknown_stale_future_bad_and_errors(self):
        self.assertEqual(len(m.validate({"data": [bar("NESN.SW")]}, T, NOW)), 1)
        bad = {"data": [bar("OTHER.SW"), bar("NESN.SW", date="2026-11-20T00:00:00+0000"),
                        bar("NESN.SW", date="2026-12-09T00:00:00+0000"), bar("6501.T", close=0),
                        bar("6501.T", close=float("nan"))]}
        self.assertEqual(m.validate(bad, T, NOW), [])
        self.assertEqual(m.validate({"error": {"code": "usage_limit_reached"}}, T, NOW), [])

    def test_merge_keeps_latest_and_drops_old_or_unknown(self):
        stored = [{"listingId": "ref:XSWX:NESN", "symbol": "NESN.SW", "mic": "XSWX", "date": "2026-11-20", "close": "80"},
                  {"listingId": "grid:XTKS:6501", "symbol": "6501.T", "mic": "XTKS", "date": "2026-10-01", "close": "1"},
                  {"listingId": "ref:XSWX:GONE", "symbol": "GONE.SW", "mic": "XSWX", "date": "2026-12-01", "close": "1"}]
        new = [{"listingId": "ref:XSWX:NESN", "symbol": "NESN.SW", "mic": "XSWX", "date": "2026-12-04", "close": "81.5"}]
        rows = m.merge(stored, new, T, NOW)
        self.assertEqual([(r["listingId"], r["close"]) for r in rows], [("ref:XSWX:NESN", "81.5")])

    def test_run_publishes_merged_rows_and_counts_usage(self):
        client = FakeClient({"schemaVersion":1,"source":"Marketstack","rows": [{"listingId": "ref:XSWX:NESN", "symbol": "NESN.SW", "mic": "XSWX", "date": "2026-12-01", "close": "80"}],
                             "usage": {"month": "2026-12", "symbols": 8}})
        asked = []
        out = m.run(ENV, client, get=lambda syms, key: asked.extend(syms) or {"data": [bar("6501.T", 3912, price_currency="JPY")]}, now=NOW)
        self.assertEqual(out["status"], "published")
        self.assertEqual(asked, ["6501.T", "NESN.SW"])
        doc = json.loads(client.objects[m.KEY])
        self.assertEqual(doc["usage"], {"month": "2026-12", "symbols": 10})
        self.assertEqual(len(doc["rows"]), 2)

    def test_monthly_cap_and_quota_and_untrusted_ref_skip_without_writing(self):
        client = FakeClient({"schemaVersion":1,"source":"Marketstack","rows": [], "usage": {"month": "2026-12", "symbols": m.MONTHLY_CAP}})
        self.assertEqual(m.run(ENV, client, get=lambda *a: self.fail("must not call"), now=NOW)["status"], "skipped_monthly_cap")

        def quota(*a):
            raise HTTPError("u", 429, "Too Many Requests", {}, io.BytesIO(b""))
        client = FakeClient({"schemaVersion":1,"source":"Marketstack","rows": [], "usage": {"month": "2026-12", "symbols": 0}})
        self.assertEqual(m.run(ENV, client, get=quota, now=NOW)["status"], "skipped_provider_quota")
        self.assertEqual(json.loads(client.objects[m.USAGE_KEY])["providerPause"],{"checkedAt":"2026-12-07T22:50:00Z","reason":"http_429"})
        self.assertEqual(json.loads(client.objects[m.KEY])["rows"], [])
        self.assertEqual(m.run({**ENV, "GITHUB_REF": "refs/heads/x"}, None, now=NOW)["status"], "skipped_untrusted_ref")

    def test_failed_or_empty_response_reserves_before_contact(self):
        client=FakeClient()
        def empty(syms,key):
            self.assertEqual(json.loads(client.objects[m.USAGE_KEY])["usage"]["symbols"],2)
            return {"data":[]}
        out=m.run(ENV,client,get=empty,now=NOW)
        self.assertEqual(out["status"],"nothing_to_publish")
        self.assertNotIn(m.KEY,client.objects)
        def fail(syms,key):
            self.assertEqual(json.loads(client.objects[m.USAGE_KEY])["usage"]["symbols"],4)
            raise TimeoutError("private URL")
        with self.assertRaises(TimeoutError):m.run(ENV,client,get=fail,now=NOW)
        self.assertEqual(json.loads(client.objects[m.USAGE_KEY])["usage"]["symbols"],4)
    def test_bad_ledger_and_failed_readback_fail_closed(self):
        client=FakeClient()
        client.objects[m.USAGE_KEY]=b"not json"
        with self.assertRaises(ValueError):m.run(ENV,client,get=lambda *a:self.fail("must not contact"),now=NOW)
        client=FakeClient()
        original=client.get_object
        def damaged(**kw):
            if kw["Key"]==m.USAGE_KEY and m.USAGE_KEY in client.objects:return {"Body":FakeBody(b"damaged")}
            return original(**kw)
        client.get_object=damaged
        with self.assertRaisesRegex(ValueError,"readback mismatch"):m.run(ENV,client,get=lambda *a:self.fail("must not contact"),now=NOW)
    def test_separate_ledger_enforces_cap_and_resets_month(self):
        client=FakeClient()
        client.objects[m.USAGE_KEY]=json.dumps({"schemaVersion":1,"source":"Marketstack","scope":"local_request_reservations","usage":{"month":"2026-12","symbols":88}}).encode()
        self.assertEqual(m.run(ENV,client,get=lambda *a:self.fail("must not contact"),now=NOW)["status"],"skipped_monthly_cap")
        next_month=datetime(2027,1,4,22,40,tzinfo=timezone.utc)
        self.assertEqual(m.run(ENV,client,get=lambda *a:{"data":[]},now=next_month)["usage"],{"month":"2027-01","symbols":2})

    def test_empty_batches_rotate_through_all_targets(self):
        many=[{"listingId":f"test:{i:02}","mic":"XSWX","symbol":f"T{i}"} for i in range(10)]
        m.load_targets=lambda path=None:many
        client=FakeClient();asked=[]
        def empty(syms,key):
            asked.extend(syms)
            return {"data":[]}
        from datetime import timedelta
        for day in range(3):
            m.run(ENV,client,get=empty,now=NOW+timedelta(days=day))
        self.assertEqual(len(set(asked[:10])),10)
        self.assertEqual(len(asked),12)
        self.assertEqual(json.loads(client.objects[m.USAGE_KEY])["usage"]["symbols"],12)
        self.assertNotIn(m.KEY,client.objects)
    def test_attempt_metadata_survives_timeout_and_month_rollover(self):
        from datetime import timedelta
        many=[{"listingId":f"test:{i}","mic":"XSWX","symbol":f"T{i}"} for i in range(8)]
        m.load_targets=lambda path=None:many
        client=FakeClient()
        def fail(*args):raise TimeoutError("private URL")
        with self.assertRaises(TimeoutError):m.run(ENV,client,get=fail,now=datetime(2026,12,31,22,40,tzinfo=timezone.utc))
        asked=[]
        out=m.run(ENV,client,get=lambda syms,key:asked.extend(syms) or {"data":[]},now=datetime(2027,1,1,22,40,tzinfo=timezone.utc))
        self.assertEqual(asked,["T4","T5","T6","T7"])
        self.assertEqual(out["usage"],{"month":"2027-01","symbols":4})
    def test_attempt_validation_fails_closed(self):
        for value in ([],{"test":"2026-12-08"},{"test":"bad"},{"test":None}):
            client=FakeClient()
            client.objects[m.USAGE_KEY]=json.dumps({"schemaVersion":1,"source":"Marketstack","scope":"local_request_reservations","usage":{"month":"2026-12","symbols":0},"lastAttemptDates":value}).encode()
            with self.assertRaises(ValueError):m.run(ENV,client,get=lambda *a:self.fail("must not contact"),now=NOW)

    def test_actual_prior_rejection_requires_explicit_review_without_spending(self):
        client=FakeClient()
        before=dict(client.objects)
        for value in ("","bad","2026-12-07T22:46:25Z","2026-12-08T00:00:00Z"):
            out=m.run({**ENV,m.REVIEW_ENV:value},client,get=lambda *a:self.fail("must not contact"),now=NOW)
            self.assertEqual(out["status"],"skipped_provider_review")
            self.assertEqual(out["usage"]["symbols"],0)
        self.assertEqual(client.objects,before)

    def test_repeated_rejection_blocks_next_month_until_new_review(self):
        for code in (401,403,429):
            client=FakeClient()
            def denied(*a):raise HTTPError("private URL",code,"denied",{},io.BytesIO(b"private"))
            result=m.run(ENV,client,get=denied,now=NOW)
            self.assertEqual(result["providerPause"]["reason"],f"http_{code}")
            before=dict(client.objects)
            next_month=datetime(2027,1,4,22,40,tzinfo=timezone.utc)
            out=m.run(ENV,client,get=lambda *a:self.fail("must not contact"),now=next_month)
            self.assertEqual(out["status"],"skipped_provider_review")
            self.assertEqual(client.objects,before)
            updated={**ENV,m.REVIEW_ENV:"2027-01-04T22:39:00Z"}
            out=m.run(updated,client,get=lambda *a:{"data":[]},now=next_month)
            self.assertEqual(out["status"],"nothing_to_publish")
            self.assertEqual(out["usage"],{"month":"2027-01","symbols":2})

    def test_explicit_error_body_pauses_without_logging_details(self):
        client=FakeClient()
        out=m.run(ENV,client,get=lambda *a:{"error":{"message":"private response"}},now=NOW)
        self.assertEqual(out["status"],"skipped_provider_error")
        self.assertNotIn("private response",json.dumps(out))
        before=dict(client.objects)
        self.assertEqual(m.run(ENV,client,get=lambda *a:self.fail("must not contact"),now=NOW+timedelta(days=1))["status"],"skipped_provider_review")
        self.assertEqual(before,client.objects)

    def test_invalid_pause_blocks_contact(self):
        client=FakeClient()
        client.objects[m.USAGE_KEY]=json.dumps({"schemaVersion":1,"source":"Marketstack","scope":"local_request_reservations","usage":{"month":"2026-12","symbols":4},"providerPause":{"checkedAt":"bad","reason":"http_429"}}).encode()
        with self.assertRaises(ValueError):m.run(ENV,client,get=lambda *a:self.fail("must not contact"),now=NOW)

    def test_never_publishes_empty(self):
        with self.assertRaises(ValueError):
            m.publish(m.snapshot([], NOW, {"month": "2026-12", "symbols": 0}), ENV, FakeClient())


if __name__ == "__main__":
    unittest.main()
