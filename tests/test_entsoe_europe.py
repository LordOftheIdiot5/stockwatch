import json
import sys
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import entsoe_europe as m
from test_entsoe_power import gl, load_ts, gen_ts, period, ACK

NOW = datetime(2026, 12, 21, 10, 20, tzinfo=timezone.utc)


def flow_doc(out_eic, in_eic, values):
    ts = (f"<TimeSeries><in_Domain.mRID>{in_eic}</in_Domain.mRID><out_Domain.mRID>{out_eic}</out_Domain.mRID>"
          f"<quantity_Measure_Unit.name>MAW</quantity_Measure_Unit.name><curveType>A01</curveType>"
          + period("2026-12-20T10:00Z", "2026-12-21T10:00Z", "PT60M", values) + "</TimeSeries>")
    return (f'<Publication_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-3:publicationdocument:7:3">'
            f"<type>A11</type>{ts}</Publication_MarketDocument>").encode()


def reader(params, token, start, end):
    t = params["documentType"]
    if t == "A65":
        eic = params["outBiddingZone_Domain"]
        return gl("A65", "A16", load_ts(eic=eic))
    if t == "A75":
        eic = params["in_Domain"]
        return gl("A75", "A16", gen_ts("B14", eic=eic) + gen_ts("B19", eic=eic, values=((1, 50), (3, 70))))
    if params["out_Domain"] == m.AREAS["FR"] and params["in_Domain"] == m.AREAS["ES"]:
        return ACK
    out, into = params["out_Domain"], params["in_Domain"]
    big = out < into
    return flow_doc(out, into, [(1, 1000 if big else 200), (2, 900 if big else 300)])


def blocks(*periods, curve="A03"):
    """One flow, AT to DE-LU, as ENTSO-E sends it: (start, end, resolution, values) per period."""
    at, de = m.AREAS["AT"], m.AREAS["DE-LU"]
    body = "".join(period(*p) for p in periods)
    raw = (f'<Publication_MarketDocument xmlns="urn:iec62325.351:tc57wg16:451-3:publicationdocument:7:3"><type>A11</type>'
           f"<TimeSeries><in_Domain.mRID>{de}</in_Domain.mRID><out_Domain.mRID>{at}</out_Domain.mRID>"
           f"<quantity_Measure_Unit.name>MAW</quantity_Measure_Unit.name><curveType>{curve}</curveType>{body}</TimeSeries>"
           "</Publication_MarketDocument>").encode()
    start, end = datetime(2026, 12, 20, 10, tzinfo=timezone.utc), datetime(2026, 12, 21, 10, tzinfo=timezone.utc)
    parsed = m.parse_flow(raw, {"documentType": "A11", "out_Domain": at, "in_Domain": de}, start, end)
    return [[h[8:13], v] for h, v in m.hourly(parsed["points"])]


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        self.t += 0.01
        return self.t


class EntsoeEuropeTest(unittest.TestCase):
    def test_plan_covers_every_area_and_border_once(self):
        borders = {tuple(sorted(b)) for b in m.BORDERS + m.MORE_BORDERS}
        self.assertEqual(len(borders), len(m.BORDERS + m.MORE_BORDERS))
        self.assertTrue(all(a in m.AREAS and b in m.AREAS for a, b in m.BORDERS))
        self.assertFalse([b for b in m.BORDERS if b[0][:2] == b[1][:2] and b[0][:2] in ("NO", "SE", "DK")])
        jobs = list(m.plan(NOW))
        self.assertEqual(len(jobs), 2 * len(m.AREAS) + 2 * len(m.BORDERS + m.MORE_BORDERS))
        (_, start, end) = (None, *jobs[0][3])
        self.assertEqual((start.isoformat(), end.isoformat()), ("2026-12-20T10:00:00+00:00", "2026-12-21T10:00:00+00:00"))

    def test_the_border_areas_are_asked_for_flows_only(self):
        self.assertFalse(set(m.BORDER_AREAS) & set(m.AREAS))
        self.assertEqual(len(set(m.EIC.values())), len(m.EIC))
        asked = [(meta, params) for meta, params, _, _ in m.plan(NOW)]
        self.assertFalse([meta for meta, _ in asked if meta[0] == "area" and meta[1] in m.BORDER_AREAS])
        for a in m.BORDER_AREAS:
            both = {(p["out_Domain"], p["in_Domain"]) for meta, p in asked if meta[0] == "flow" and a in meta[1].split(">")}
            self.assertTrue(both and both == {(y, x) for x, y in both}, a)

    def test_hourly_keeps_complete_hours_only(self):
        pts = [["2026-12-21T08:00:00Z", 15, 10.0], ["2026-12-21T08:15:00Z", 15, 20.0],
               ["2026-12-21T08:30:00Z", 15, 30.0], ["2026-12-21T08:45:00Z", 15, 40.0],
               ["2026-12-21T09:00:00Z", 15, 10.0], ["2026-12-21T09:30:00Z", 15, 10.0]]
        self.assertEqual(m.hourly(pts), [["2026-12-21T08:00:00Z", 25.0]])

    def test_a_flow_that_does_not_change_keeps_its_hours(self):
        # 15-minute values: 400 for five quarters, then 0 until the period ends
        self.assertEqual(blocks(("2026-12-20T10:00Z", "2026-12-20T13:00Z", "PT15M", [(1, 400), (6, 0)])),
                         [["20T10", 400], ["20T11", 100], ["20T12", 0]])

    def test_nothing_is_filled_after_a_period_or_between_two(self):
        got = blocks(("2026-12-20T10:00Z", "2026-12-20T12:00Z", "PT60M", [(1, 400)]),
                     ("2026-12-20T15:00Z", "2026-12-20T16:00Z", "PT60M", [(1, 90)]))
        self.assertEqual(got, [["20T10", 400], ["20T11", 400], ["20T15", 90]])   # 12, 13, 14 and all after 16 stay missing

    def test_a_period_that_ends_inside_an_hour_does_not_give_that_hour(self):
        self.assertEqual(blocks(("2026-12-20T10:00Z", "2026-12-20T11:30Z", "PT15M", [(1, 400)])), [["20T10", 400]])

    def test_a_gap_in_a_curve_that_lists_every_interval_stays_a_gap(self):
        self.assertEqual(blocks(("2026-12-20T10:00Z", "2026-12-20T13:00Z", "PT60M", [(1, 400), (3, 200)]), curve="A01"),
                         [["20T10", 400], ["20T12", 200]])

    def test_a_flow_is_never_negative_and_two_answers_for_one_hour_are_refused(self):
        with self.assertRaises(ValueError):
            blocks(("2026-12-20T10:00Z", "2026-12-20T11:00Z", "PT60M", [(1, -5)]))
        with self.assertRaises(ValueError):
            blocks(*[("2026-12-20T10:00Z", "2026-12-20T11:00Z", "PT60M", [(1, v)]) for v in (5, 6)])

    def test_collect_areas_flows_and_net(self):
        doc = m.collect("token", NOW, reader=reader, clock=Clock())
        fi = doc["areas"]["FI"]
        self.assertEqual(fi["load"]["status"], "ok")
        self.assertEqual(fi["load"]["hourly"][0], ["2026-12-20T10:00:00Z", 9000.0])
        self.assertEqual(fi["generation"]["types"]["B14"]["hourly"][1], ["2026-12-20T11:00:00Z", 110.0])
        self.assertEqual([r[0] for r in fi["generation"]["types"]["B19"]["hourly"]],
                         ["2026-12-20T10:00:00Z", "2026-12-20T12:00:00Z"])  # the missing hour stays missing
        de_at = doc["flows"]["DE-LU>AT"]
        self.assertEqual((de_at["from"], de_at["to"], de_at["aToB"]["status"], de_at["bToA"]["status"]),
                         ("DE-LU", "AT", "ok", "ok"))
        a, b = de_at["aToB"]["hourly"][0][1], de_at["bToA"]["hourly"][0][1]
        self.assertEqual(de_at["netAToB"][0], ["2026-12-20T10:00:00Z", a - b])
        fr_es = doc["flows"]["FR>ES"]
        self.assertEqual(fr_es["aToB"]["status"], "no_data")
        self.assertNotIn("netAToB", fr_es)  # never a net from one direction
        self.assertNotIn("token", json.dumps(doc))
        self.assertEqual(doc["okSeries"], 2 * len(m.AREAS) + 2 * len(m.BORDERS + m.MORE_BORDERS) - 1)

    def test_no_token_and_provider_block(self):
        doc = m.collect("", NOW, reader=reader, clock=Clock())
        self.assertEqual(doc["okSeries"], 0)
        self.assertEqual(doc["areas"]["DE-LU"]["load"]["status"], "awaiting_token")
        calls = []

        def limited(params, token, start, end):
            calls.append(params)
            raise urllib.error.HTTPError("u", 429, "limit", {}, None)
        doc = m.collect("token", NOW, reader=limited, clock=Clock(), workers=1)
        self.assertEqual(len(calls), 1)
        calls.clear()
        m.collect("token", NOW, reader=limited, clock=Clock())
        self.assertLessEqual(len(calls), m.WORKERS)  # only requests already in flight
        self.assertEqual(doc["areas"]["AL"]["generation"]["status"], "skipped_provider_limit")

    def test_time_budget(self):
        class Slow(Clock):
            def __call__(self):
                self.t += 60
                return self.t
        doc = m.collect("token", NOW, reader=reader, clock=Slow())
        self.assertGreater(doc["okSeries"], 0)
        self.assertEqual(doc["flows"]["GR>AL"]["bToA"]["status"], "skipped_time_budget")


    def test_rotation_and_carry_over(self):
        class Budget(Clock):  # the budget runs out after about 30 requests
            def __call__(self):
                self.t += 20
                return self.t
        first = m.collect("token", NOW, reader=reader, clock=Budget(), workers=1)
        done = {k for k, a in first["areas"].items() if a["load"]["status"] == "ok"}
        self.assertTrue(done and "AL" in done and "SK" not in done)
        later = NOW.replace(hour=13)
        second = m.collect("token", later, reader=reader, clock=Budget(), workers=1, previous=first)
        # never-fetched series go first; earlier ones are kept with their own fetchedAt
        def fetched(doc, fresh_only):
            rows = [(k, kind, r) for k, a in doc["areas"].items() for kind, r in a.items() if kind != "eic"]
            rows += [(k, side, f[side]) for k, f in doc["flows"].items() for side in ("aToB", "bToA")]
            return {(k, kind) for k, kind, r in rows if r["status"] == "ok" and not (fresh_only and r.get("carried"))}
        new = fetched(second, True)
        self.assertTrue(new and new.isdisjoint(fetched(first, False)))
        al = second["areas"]["AL"]["load"]
        self.assertEqual((al["status"], al.get("carried"), al["fetchedAt"]), ("ok", True, "2026-12-21T10:20:00Z"))
        self.assertEqual(second["carriedSeries"], sum(1 for a in second["areas"].values()
                                                       for k in ("load", "generation") if a[k].get("carried"))
                         + sum(1 for f in second["flows"].values() for k in ("aToB", "bToA") if f[k].get("carried")))
        # nothing older than KEEP_HOURS is carried
        third = m.collect("", NOW.replace(day=23), reader=reader, clock=Clock(), previous=first)
        self.assertEqual(third["carriedSeries"], 0)

    def test_parallel_collect_matches_serial(self):
        a = m.collect("token", NOW, reader=reader, clock=Clock(), workers=1)
        b = m.collect("token", NOW, reader=reader, clock=Clock())
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
