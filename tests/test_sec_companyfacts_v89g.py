import sys,unittest,json
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from sec_companyfacts import parse,TAGS,PERIOD_TYPES
class SECCompanyFacts(unittest.TestCase):
    def test_as_filed_period_and_units(self):
        row={"start":"2025-01-01","end":"2025-12-31","filed":"2026-02-01","accn":"0000000001-26-000001","form":"10-K","val":123}
        payload={"cik":1,"facts":{"us-gaap":{"Revenues":{"units":{"USD":[row,dict(row,accn="0000000001-26-000002",val=124),dict(row,filed="2027-01-01")],"EUR":[row]}}}}}
        records=parse("0000000001",payload,date(2026,11,19))
        self.assertEqual(len(records),2)
        self.assertEqual({r["value"] for r in records.values()},{123,124})
        self.assertTrue(all(r["unit"]=="USD" and r["start"]=="2025-01-01" for r in records.values()))
    def test_wrong_issuer_rejected(self):
        with self.assertRaisesRegex(ValueError,"cik_mismatch"):parse("0000000001",{"cik":2},date(2026,11,19))

    def test_all_reviewed_period_and_unit_contracts(self):
        contract=json.loads((Path(__file__).resolve().parent/"fixtures/sec-period-contract.json").read_text())["concepts"]
        self.assertEqual({k:[v,PERIOD_TYPES[k]] for k,v in TAGS.items()},contract)
        today=date(2026,12,9)
        row={"end":"2025-12-31","filed":"2026-03-01","accn":"0000000001-26-000001","form":"10-K","val":0}
        def run(tag,unit,raw):
            return parse("0000000001",{"cik":1,"facts":{"us-gaap":{tag:{"units":{unit:[raw]}}}}},today)
        for tag,(unit,period) in contract.items():
            with self.subTest(tag=tag):
                good=dict(row,start="2025-12-31") if period=="duration" else dict(row)
                bad=dict(row) if period=="duration" else dict(row,start="2025-12-31")
                self.assertEqual(len(run(tag,unit,good)),1)
                self.assertEqual(run(tag,unit,bad),{})
                self.assertEqual(run(tag,"EUR" if unit=="USD" else "USD",good),{})
                self.assertEqual(run(tag,unit,dict(good,start="")), {})
                self.assertEqual(run(tag,unit,dict(good,val=9007199254740992)),{})
                self.assertEqual(run(tag,unit,dict(good,val=10**400)),{})
                self.assertEqual(run(tag,unit,dict(good,val=True)),{})
                if period=="duration":
                    self.assertEqual(run(tag,unit,dict(good,start=None)),{})
                else:
                    self.assertEqual(len(run(tag,unit,dict(good,start=None))),1)
