import io
import json
import sys
import tempfile
import unittest
import unittest.mock
import urllib.error
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import entsoe_outages as m

NOW = datetime(2026, 12, 23, 10, 20, tzinfo=timezone.utc)
ACK = b"<Acknowledgement_MarketDocument><Reason><code>999</code></Reason></Acknowledgement_MarketDocument>"


def message(doc_type="A80", mrid="m1", revision=1, status=None, start="2026-12-20T00:00", end="2026-12-30T00:00",
            points=((1, 0),), nominal=900, business="A54", name="GRAVELINES 1", psr="B14"):
    (sd, st), (ed, et) = start.split("T"), end.split("T")
    unit = "production_RegisteredResource.pSRType.powerSystemResources"
    who = (f"<production_RegisteredResource.name>GRAVELINES</production_RegisteredResource.name>"
           f"<production_RegisteredResource.pSRType.psrType>{psr}</production_RegisteredResource.pSRType.psrType>"
           f"<{unit}.mRID>17W100P100P0001X</{unit}.mRID><{unit}.name>{name}</{unit}.name>"
           f'<{unit}.nominalP unit="MAW">{nominal}</{unit}.nominalP>') if doc_type == "A80" else (
        "<Asset_RegisteredResource><mRID>10T-1</mRID><name>Line A</name></Asset_RegisteredResource>")
    pts = "".join(f"<Point><position>{i}</position><quantity>{q}</quantity></Point>" for i, q in points)
    doc_status = f"<docStatus><value>{status}</value></docStatus>" if status else ""
    return (f'<Unavailability_MarketDocument xmlns="urn:x"><mRID>{mrid}</mRID><revisionNumber>{revision}</revisionNumber>'
            f"<type>{doc_type}</type><createdDateTime>2026-12-22T08:00:05Z</createdDateTime>{doc_status}<TimeSeries>"
            f"<businessType>{business}</businessType><start_DateAndOrTime.date>{sd}</start_DateAndOrTime.date>"
            f"<start_DateAndOrTime.time>{st}:00Z</start_DateAndOrTime.time><end_DateAndOrTime.date>{ed}</end_DateAndOrTime.date>"
            f"<end_DateAndOrTime.time>{et}:00Z</end_DateAndOrTime.time><quantity_Measure_Unit.name>MAW</quantity_Measure_Unit.name>"
            f"{who}<Available_Period><timeInterval><start>{start}Z</start><end>{end}Z</end></timeInterval>"
            f"<resolution>PT60M</resolution>{pts}</Available_Period></TimeSeries></Unavailability_MarketDocument>").encode()


def zipped(*docs):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i, d in enumerate(docs):
            z.writestr(f"{i:03}.xml", d)
    return buf.getvalue()


def reader_for(plants=None, lines=None):
    def reader(params, token, start, end):
        if params["documentType"] == "A80":
            return (plants or {}).get(params["biddingZone_Domain"], ACK)
        return (lines or {}).get((params["out_Domain"], params["in_Domain"]), ACK)
    return reader


FR, ES = m.europe.AREAS["FR"], m.europe.AREAS["ES"]


def collect(plants=None, lines=None, **kw):
    return m.collect("token", kw.pop("now", NOW), kw.pop("reader", reader_for(plants, lines)), **kw)


class LinesOnlyTest(unittest.TestCase):
    """The owner chose lines only on 23 Dec 2026."""

    def test_plants_are_off_never_asked_and_dropped_from_an_older_file(self):
        self.assertIs(m.PLANTS, False)
        self.assertEqual({p["documentType"] for _, p in m.plan()}, {"A78"})
        with unittest.mock.patch.object(m, "PLANTS", True):
            before = collect({FR: message()}, {(FR, ES): message("A78", "l1")})
        self.assertEqual({o["what"] for o in before["outages"]}, {"plant", "line"})
        after = collect(lines={(FR, ES): message("A78", "l1")}, previous=before, now=NOW + timedelta(hours=1))
        self.assertEqual([s["id"] for s in after["sources"]], ["entsoe-lines"])
        self.assertEqual({o["what"] for o in after["outages"]}, {"line"})
        self.assertEqual({q["what"] for q in after["queries"]}, {"line"})
        self.assertNotIn("GRAVELINES", json.dumps(after))


class OutageTest(unittest.TestCase):
    def setUp(self):  # the plant part stays tested, for the day the owner allows it
        switch = unittest.mock.patch.object(m, "PLANTS", True)
        switch.start()
        self.addCleanup(switch.stop)

    def test_plant_unit(self):
        doc = collect({FR: zipped(message(points=((1, 0), (100, 300))))})
        (o,) = doc["outages"]
        self.assertEqual((o["what"], o["unit"], o["fuel"], o["zone"], o["kind"]), ("plant", "GRAVELINES 1", "Nuclear", "FR", "fault"))
        self.assertEqual((o["mwOut"], o["mwTotal"], o["mwAvailable"]), (900.0, 900.0, 0.0))  # hour 83 is in the first block
        self.assertEqual((o["start"], o["end"], o["updated"]), ("2026-12-20T00:00:00Z", "2026-12-30T00:00:00Z", "2026-12-22T08:00:05Z"))

    def test_later_block_counts_when_it_covers_now(self):
        (o,) = collect({FR: zipped(message(points=((1, 0), (80, 300))))})["outages"]
        self.assertEqual(o["mwOut"], 600.0)

    def test_newest_version_wins_and_withdrawn_is_removed(self):
        docs = zipped(message(revision=1, nominal=500), message(revision=3, nominal=900), message(revision=2, nominal=700),
                      message(mrid="gone", revision=1), message(mrid="gone", revision=2, status="A13"),
                      message(mrid="cancelled", status="A09"))
        self.assertEqual([(o["message"], o["revision"]) for o in collect({FR: docs})["outages"]], [("m1", 3)])

    def test_a_withdrawal_under_the_other_direction_counts(self):
        doc = collect(lines={(FR, ES): message("A78", "l1"), (ES, FR): message("A78", "l1", 2, status="A13")})
        self.assertEqual(doc["outages"], [])

    def test_small_unknown_and_finished_are_left_out(self):
        docs = zipped(message(mrid="small", points=((1, 850),)), message(mrid="over", points=((1, 950),)),
                      message(mrid="none", points=()), message(mrid="ended", end="2026-12-23T10:00"),
                      message(mrid="later", start="2026-12-26T00:00"))
        doc = collect({FR: docs})
        self.assertEqual(doc["outages"], [])
        self.assertEqual(doc["leftOutPlantMessages"], 3)

    def test_line_has_no_invented_loss(self):
        (o,) = collect(lines={(FR, ES): message("A78", "l1", points=((1, 1200),), business="A53")})["outages"]
        self.assertEqual((o["from"], o["to"], o["mwOut"], o["mwAvailable"], o["kind"]), ("FR", "ES", None, 1200.0, "planned"))
        self.assertEqual(o["assets"], [{"eic": "10T-1", "name": "Line A"}])

    def test_one_value_holds_for_the_whole_period_at_any_resolution(self):
        doc = collect({FR: message(points=((1, 100),)).replace(b"PT60M", b"P1Y")})
        self.assertEqual(doc["outages"][0]["mwOut"], 800.0)

    def test_next_run_asks_only_for_what_is_missing_or_old(self):
        def flaky(params, *a):
            if params.get("biddingZone_Domain") == FR:
                raise TimeoutError()
            return ACK
        first = collect(reader=flaky)
        self.assertEqual(first["coveredQueries"], len(first["queries"]) - 1)
        self.assertTrue(m.due(first, NOW + timedelta(hours=1)))
        calls = []

        def second(params, *a):
            calls.append(params)
            return message() if params.get("biddingZone_Domain") == FR else ACK
        doc = collect(reader=second, previous=first, now=NOW + timedelta(hours=1))
        self.assertEqual([c["biddingZone_Domain"] for c in calls], [FR])
        self.assertEqual((doc["coveredQueries"], len(doc["outages"])), (len(doc["queries"]), 1))
        self.assertFalse(m.due(doc, NOW + timedelta(hours=1, minutes=30)))

    def test_a_query_that_keeps_failing_goes_last(self):
        def stuck(params, *a):
            raise TimeoutError()
        ticks = iter([0] * 4)
        first = collect(reader=stuck, workers=1, clock=lambda: next(ticks, m.RUN_SECONDS + 1))
        failed = [q["key"] for q in first["queries"] if q["status"] == "unavailable"]
        self.assertEqual(failed, ["AL", "AT", "BA"])
        asked = []

        def note(params, *a):
            asked.append(params)
            return ACK
        collect(reader=note, workers=1, previous=first, now=NOW + timedelta(hours=1))
        self.assertEqual([p["biddingZone_Domain"] for p in asked[-3:]], [m.europe.AREAS[k] for k in failed])

    def test_one_bad_message_does_not_lose_the_rest(self):
        doc = collect({FR: zipped(message(mrid="bad", business="B99"), message())})
        self.assertEqual([o["message"] for o in doc["outages"]], ["m1"])
        self.assertEqual(next(q for q in doc["queries"] if q["key"] == "FR")["skipped"], {"business_type": 1})

    def test_reads_every_page_and_refuses_a_cut_list(self):
        full = zipped(*[message(mrid=f"a{i}") for i in range(m.PAGE)])

        def paged(params, token, start, end):
            if params.get("biddingZone_Domain") != FR:
                return ACK
            return zipped(message(mrid="last")) if params.get("offset") == "200" else full
        self.assertEqual(len(collect(reader=paged)["outages"]), m.PAGE + 1)
        doc = collect(reader=lambda p, *a: full if p.get("biddingZone_Domain") == FR else ACK)
        self.assertEqual(next(q for q in doc["queries"] if q["key"] == "FR")["reason"], "too_many_messages")

    def test_time_limit_also_stops_a_long_answer(self):
        full = zipped(*[message(mrid=f"a{i}") for i in range(m.PAGE)])
        ticks = iter([0, 1])  # deadline set, query started; after that the budget is spent
        calls = []

        def paged(params, *a):
            calls.append(1)
            return full
        doc = collect(reader=paged, workers=1, clock=lambda: next(ticks, m.RUN_SECONDS + 1))
        self.assertEqual(len(calls), 1)
        self.assertEqual(doc["queries"][0]["reason"], "time_budget")
        self.assertEqual(doc["outages"], [])

    def test_failed_query_keeps_recent_rows_then_drops_them(self):
        first = collect({FR: message()})

        def down(params, *a):
            raise urllib.error.HTTPError("x", 503, "", {}, None)
        soon = collect(reader=down, previous=first, now=NOW + timedelta(hours=3))
        self.assertEqual([o["id"] for o in soon["outages"]], ["entsoe:m1"])
        self.assertEqual(soon["okQueries"], 0)
        again = collect(reader=down, previous=soon, now=NOW + timedelta(hours=13))
        self.assertEqual(again["outages"], [])

    def test_provider_limit_stops_requests(self):
        calls = []

        def limited(params, *a):
            calls.append(1)
            raise urllib.error.HTTPError("x", 429, "", {}, None)
        doc = collect(reader=limited, workers=1)
        self.assertEqual(len(calls), 1)
        self.assertIn("skipped_provider_limit", {q["status"] for q in doc["queries"]})

    def test_rights_are_stated_and_plants_can_be_left_out(self):
        by = {s["id"]: s["openLicence"] for s in collect()["sources"]}
        self.assertEqual(by, {"entsoe-lines": True, "entsoe-plants": False})
        try:
            m.PLANTS = False
            doc = collect({FR: message()})
        finally:
            m.PLANTS = True
        self.assertEqual([s["id"] for s in doc["sources"]], ["entsoe-lines"])
        self.assertEqual(doc["outages"], [])
        asked = {p["documentType"] for _, p in m.plan()}
        self.assertEqual(asked, {"A80", "A78"})  # never offshore grid (A79), which is not on the open list

    def test_file_is_refreshed_every_three_hours_and_never_emptied(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data/dataset-catalog.json").write_text('{"datasets":[]}', encoding="utf-8")
            old = m.os.environ.get("STOCKWATCH_ENTSOE_TOKEN")
            m.os.environ["STOCKWATCH_ENTSOE_TOKEN"] = "secret-token"
            try:
                self.assertTrue(m.build(root, now=NOW, reader=reader_for({FR: message()})))
                self.assertIsNone(m.build(root, now=NOW + timedelta(hours=1), reader=None))
                before = (root / m.PATH).read_text(encoding="utf-8")
                self.assertNotIn("secret-token", before)

                def down(*a):
                    raise TimeoutError()
                with self.assertRaises(SystemExit):
                    m.build(root, now=NOW + timedelta(hours=4), reader=down)
                self.assertEqual((root / m.PATH).read_text(encoding="utf-8"), before)
            finally:
                m.os.environ.pop("STOCKWATCH_ENTSOE_TOKEN")
                if old is not None:
                    m.os.environ["STOCKWATCH_ENTSOE_TOKEN"] = old
            self.assertEqual(json.loads((root / "data/dataset-catalog.json").read_text(encoding="utf-8"))["datasets"][0]["records"], 1)


if __name__ == "__main__":
    unittest.main()
