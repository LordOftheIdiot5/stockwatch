import hashlib
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch
import fingrid_c07_canary as c

ENV = dict(GITHUB_EVENT_NAME="workflow_dispatch", GITHUB_REF="refs/heads/main", GITHUB_RUN_ATTEMPT="1", C07_MODE="fingrid-c07", C07_APPROVAL=c.DIGEST)
VALUES = {
181: [3153.75,3136.52,3101.52,3081.5,3052.22,3054.82,3038.85,3033.99,3014.98,3009.35,3016.5,2994.52,2989.85,2977.18,2963.34,2951.34,2946.16,2952.34,2959.63,2994.63],
191: [1430.05,1428.5,1419.06,1417.94,1419,1409.29,1390.95,1384.94,1395.32,1400.61,1412.42,1415.84,1413.16,1412.44,1416.33,1429.38,1437.72,1446.88,1449,1451.94],
192: [11117.2,11079.6,11028.4,11005.6,10982.8,10971.2,10954.1,10940.1,10928.4,10943.3,10952.9,10944.8,10941.2,10924.3,10928.7,10957.1,11029,11062.2,11066.4,11094.9],
193: [11417.6,11399.4,11355,11335.7,11346.1,11357.4,11356.2,11351.8,11386.4,11368.6,11346.4,11326.6,11305,11289.5,11280,11265.2,11211.8,11213.1,11219.7,11233.9],
}
NAMES = {181:"Wind power production",191:"Hydro power production",192:"Electricity production",193:"Electricity consumption"}


def fixtures():
    # Only the delta uses actual source values. Baseline rows here are synthetic
    # identity placeholders; the accepted owner replay covers the real baseline.
    old = [{"revision": str(n)} for n in range(24499)]
    rows = []
    start = datetime.fromisoformat("2026-12-14T00:15:00+00:00")
    for i, values in VALUES.items():
        for n, value in enumerate(values):
            t = start + n * timedelta(minutes=3)
            r = dict(id=str(i), datasetId=i, name=NAMES[i], unit="MW", time=t.isoformat(), endTime=(t+timedelta(minutes=3)).isoformat(), value=value)
            r["revision"] = hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest()
            r["firstRetrievedAt"] = "2026-12-14T01:17:32+00:00"
            rows.append(r)
    return {"rows":old}, {"rows":old+rows}


class Canary(unittest.TestCase):
    def setUp(self):
        self.old, self.new = fixtures()
        self.raw = c.canonical(c.delta_document(self.old, self.new))

    def test_exact_owner_digest(self):
        self.assertEqual(c.checked_payload(self.raw), self.raw)
        self.assertEqual(len(self.raw), 23192)

    def test_gate(self):
        self.assertTrue(c.approved(ENV))
        for k in ENV:
            self.assertFalse(c.approved(dict(ENV, **{k:"wrong"})))

    def test_baseline_removal_and_duplicate(self):
        for rows in (self.new["rows"][1:], self.new["rows"]+[self.new["rows"][0]]):
            with self.assertRaises(ValueError): c.delta_document(self.old,{"rows":rows})

    def test_order_independent(self):
        self.assertEqual(c.canonical(c.delta_document(self.old,{"rows":list(reversed(self.new["rows"]))})),self.raw)

    def test_no_client_on_invalid_approval_or_payload(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"payload"; p.write_bytes(self.raw)
            factory, writer = Mock(), Mock()
            with self.assertRaises(ValueError): c.write_once(p, {}, factory, writer)
            p.write_bytes(b"!"+self.raw[1:])
            with self.assertRaises(ValueError): c.write_once(p, ENV, factory, writer)
            factory.assert_not_called(); writer.assert_not_called()

    def test_single_exact_writer_call(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"payload"; p.write_bytes(self.raw)
            factory, writer = Mock(), Mock(return_value="created")
            receipt = c.write_once(p, ENV, factory, writer)
            writer.assert_called_once_with(factory.return_value,self.raw,c.KEY,{"type":"fingrid-canary","publicpublication":"false"},"application/json")
            self.assertTrue(receipt["readbackVerified"])
            self.assertFalse(receipt["productionAdmission"])


if __name__ == "__main__": unittest.main()
