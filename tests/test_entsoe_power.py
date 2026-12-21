import json
import sys
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import entsoe_power as m

NOW = datetime(2026, 12, 21, 10, 20, tzinfo=timezone.utc)
FI = m.ZONES["FI"]


def period(start, end, res, points, tag="quantity"):
    pts = "".join(f"<Point><position>{i}</position><{tag}>{v}</{tag}></Point>" for i, v in points)
    return (f"<Period><timeInterval><start>{start}</start><end>{end}</end></timeInterval>"
            f"<resolution>{res}</resolution>{pts}</Period>")


def gl(doc_type, process, series):
    return (f'<GL_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-6:generationloaddocument:3:0">'
            f"<type>{doc_type}</type><process.processType>{process}</process.processType>{series}</GL_MarketDocument>").encode()


def load_ts(eic=FI, unit="MAW", body=None):
    body = body or period("2026-12-20T10:00Z", "2026-12-21T10:00Z", "PT60M", [(1, 9000), (2, 9100), (24, 9500)])
    return (f"<TimeSeries><outBiddingZone_Domain.mRID>{eic}</outBiddingZone_Domain.mRID>"
            f"<quantity_Measure_Unit.name>{unit}</quantity_Measure_Unit.name><curveType>A01</curveType>{body}</TimeSeries>")


def gen_ts(psr, eic=FI, out=False, values=((1, 100), (2, 110))):
    dom = (f"<outBiddingZone_Domain.mRID>{eic}</outBiddingZone_Domain.mRID>" if out
           else f"<inBiddingZone_Domain.mRID>{eic}</inBiddingZone_Domain.mRID>")
    return (f"<TimeSeries>{dom}<quantity_Measure_Unit.name>MAW</quantity_Measure_Unit.name>"
            f"<MktPSRType><psrType>{psr}</psrType></MktPSRType><curveType>A01</curveType>"
            + period("2026-12-20T10:00Z", "2026-12-21T10:00Z", "PT60M", values) + "</TimeSeries>")


def price_doc(series):
    return (f'<Publication_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-3:publicationdocument:7:3">'
            f"<type>A44</type>{series}</Publication_MarketDocument>").encode()


def price_ts(res, values, eic=FI, cur="EUR"):
    return (f"<TimeSeries><in_Domain.mRID>{eic}</in_Domain.mRID><out_Domain.mRID>{eic}</out_Domain.mRID>"
            f"<currency_Unit.name>{cur}</currency_Unit.name><price_Measure_Unit.name>MWH</price_Measure_Unit.name>"
            f"<curveType>A03</curveType>" + period("2026-12-21T00:00Z", "2026-12-22T00:00Z", res, values, "price.amount")
            + "</TimeSeries>")


ACK = b'<Acknowledgement_MarketDocument xmlns="x"><Reason><code>999</code></Reason></Acknowledgement_MarketDocument>'


class EntsoePowerTest(unittest.TestCase):
    def window(self, kind, zone="FI"):
        for z, k, params, parser, (start, end) in m.plan(NOW):
            if z == zone and k == kind:
                return params, start, end
        raise AssertionError(kind)

    def test_plan_requests_and_windows(self):
        rows = list(m.plan(NOW))
        self.assertEqual(len(rows), 9)
        self.assertEqual({r[0] for r in rows}, {"FI", "DK1", "DK2"})
        params, start, end = self.window("load")
        self.assertEqual(params, {"documentType": "A65", "processType": "A16", "outBiddingZone_Domain": FI})
        self.assertEqual((start.isoformat(), end.isoformat()), ("2026-12-19T10:00:00+00:00", "2026-12-21T10:00:00+00:00"))
        params, start, end = self.window("price")
        self.assertEqual(params["contract_MarketAgreement.type"], "A01")
        self.assertEqual((end - start).days, 2)

    def test_load_points_and_guards(self):
        params, start, end = self.window("load")
        out = m.parse_load(gl("A65", "A16", load_ts()), params, start, end)
        self.assertEqual(out["points"][0], ["2026-12-20T10:00:00Z", 60, 9000.0])
        self.assertEqual(len(out["points"]), 3)  # gaps stay gaps
        for bad in (gl("A65", "A01", load_ts()), gl("A65", "A16", load_ts(eic="X")), gl("A65", "A16", load_ts(unit="KWH"))):
            with self.assertRaises(ValueError):
                m.parse_load(bad, params, start, end)
        with self.assertRaises(m.base.NoData):
            m.parse_load(ACK, params, start, end)

    def test_generation_by_type_skips_consumption(self):
        params, start, end = self.window("generation")
        doc = gl("A75", "A16", gen_ts("B14", values=((1, 4000),)) + gen_ts("B19") + gen_ts("B10", out=True, values=((1, 50),)))
        out = m.parse_generation(doc, params, start, end)
        self.assertEqual(sorted(out["types"]), ["B14", "B19"])
        self.assertEqual(out["types"]["B19"]["name"], "Wind onshore")
        self.assertEqual(out["types"]["B14"]["points"], [["2026-12-20T10:00:00Z", 60, 4000.0]])
        with self.assertRaises(ValueError):
            m.parse_generation(gl("A75", "A16", gen_ts("Z99")), params, start, end)
        with self.assertRaises(ValueError):
            m.parse_generation(gl("A75", "A16", gen_ts("B16", values=((1, -5),))), params, start, end)

    def test_price_keeps_finest_resolution_and_negative_prices(self):
        params, start, end = self.window("price")
        doc = price_doc(price_ts("PT60M", [(1, 50), (2, 60)]) + price_ts("PT15M", [(1, 49.5), (2, -3.2), (5, 61)]))
        out = m.parse_price(doc, params, start, end)
        pts = out["points"]  # A03: each price holds to the next point
        self.assertEqual((len(pts), {p[1] for p in pts}), (96, {15}))
        self.assertEqual(pts[1], ["2026-12-21T00:15:00Z", 15, -3.2])
        self.assertEqual([p[2] for p in pts[:5]], [49.5, -3.2, -3.2, -3.2, 61])
        with self.assertRaises(ValueError):
            m.parse_price(price_doc(price_ts("PT60M", [(1, 50)], cur="NOK")), params, start, end)
        with self.assertRaises(ValueError):
            m.parse_price(price_doc(price_ts("PT60M", [(1, 50)], eic="X")), params, start, end)

    def test_price_second_sequence_ignored(self):
        params, start, end = self.window("price")
        main = price_ts("PT60M", [(1, 50)])
        extra = price_ts("PT60M", [(1, 70)]).replace("<curveType>", "<classificationSequence_AttributeInstanceComponent.position>2</classificationSequence_AttributeInstanceComponent.position><curveType>")
        out = m.parse_price(price_doc(main + extra), params, start, end)
        self.assertEqual({p[2] for p in out["points"]}, {50.0})
        self.assertEqual(len(out["points"]), 24)

    def test_a03_blocks_expand_to_next_point_and_period_end(self):
        params, start, end = self.window("generation")
        ts = gen_ts("B14", values=((1, 4000), (3, 4100), (23, 4200))).replace("<curveType>A01", "<curveType>A03")
        out = m.parse_generation(gl("A75", "A16", ts), params, start, end)["types"]["B14"]["points"]
        self.assertEqual([p[2] for p in out], [4000, 4000] + [4100] * 20 + [4200] * 2)
        bad = gen_ts("B14", values=((2, 1),)).replace("<curveType>A01", "<curveType>A03")
        with self.assertRaises(ValueError):
            m.parse_generation(gl("A75", "A16", bad), params, start, end)

    def test_server_error_retried_once_client_error_not(self):
        calls = []
        def reader(params, token, start, end):
            calls.append(params["documentType"])
            if len(calls) == 1:
                raise urllib.error.HTTPError("x", 599, "busy", {}, None)
            if params["documentType"] == "A65":
                return gl("A65", "A16", load_ts())
            raise urllib.error.HTTPError("x", 400, "bad", {}, None)
        doc = m.collect("T", NOW, reader)
        self.assertEqual(calls[:3], ["A65", "A65", "A75"])
        self.assertEqual(doc["zones"]["FI"]["load"]["status"], "ok")
        self.assertEqual(calls.count("A75"), 3)  # one per zone, no retry after 400

    def test_collect_statuses_and_no_token_never_calls(self):
        calls = []
        def reader(params, token, start, end):
            calls.append(params)
            raise AssertionError("must not be called")
        doc = m.collect("", NOW, reader)
        self.assertEqual(calls, [])
        self.assertEqual({v["status"] for z in doc["zones"].values() for v in z.values()}, {"awaiting_token"})
        self.assertIn("19 Dec 2026", doc["rights"])

    def test_limit_stops_and_token_never_written(self):
        seen = []
        def reader(params, token, start, end):
            seen.append(params["documentType"])
            if params["documentType"] == "A65":
                return gl("A65", "A16", load_ts())
            raise urllib.error.HTTPError("https://x?securityToken=SECRET", 429, "limit", {}, None)
        doc = m.collect("SECRET", NOW, reader)
        self.assertEqual(seen, ["A65", "A75"])
        fi = doc["zones"]["FI"]
        self.assertEqual((fi["load"]["status"], fi["generation"]["status"], fi["price"]["status"]), ("ok", "unavailable", "skipped_provider_limit"))
        self.assertEqual(doc["okSeries"], 1)
        self.assertNotIn("SECRET", json.dumps(doc))

    def test_empty_run_keeps_previous_file(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "data").mkdir()
            (root / m.PATH).write_text("previous", encoding="utf-8")
            old = os.environ.pop("STOCKWATCH_ENTSOE_TOKEN", None)
            try:
                with self.assertRaises(SystemExit):
                    m.build(root)
            finally:
                if old is not None:
                    os.environ["STOCKWATCH_ENTSOE_TOKEN"] = old
            self.assertEqual((root / m.PATH).read_text(encoding="utf-8"), "previous")

    def test_open_collector_scope_unchanged(self):
        # The free-re-use file must never start requesting these datasets.
        types = {p["documentType"] for _, reqs, _, _ in [(a, b, c, d) for a, b, c, d in m.base.plan()] for p in reqs}
        self.assertFalse(types & {"A44", "A75"})


if __name__ == "__main__":
    unittest.main()
