import sys,unittest,json
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from sec_companyfacts import parse,TAGS,PERIOD_TYPES,merge_records,validate_accessions,build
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

    def test_accession_conflict_and_merge_guard(self):
        today=date(2026,12,9)
        row={"start":"2025-01-01","end":"2025-12-31","filed":"2026-03-01","accn":"0000000002-26-000001","form":"10-K","val":100}
        def run(facts):
            return parse("0000000001",{"cik":1,"facts":{"us-gaap":{k:{"units":{"USD":v}} for k,v in facts.items()}}},today)
        first=run({"Revenues":[row]})
        for patch in ({"filed":"2026-04-01"},{"form":"10-K/A"}):
            other=dict(row,**patch)
            with self.assertRaisesRegex(ValueError,"accession_metadata_conflict"):
                run({"Revenues":[row],"NetIncomeLoss":[other]})
            second=run({"NetIncomeLoss":[other]})
            before=json.dumps(first,sort_keys=True)
            with self.assertRaisesRegex(ValueError,"accession_metadata_conflict"):
                merge_records(first,second)
            self.assertEqual(json.dumps(first,sort_keys=True),before)
        valid=run({"Revenues":[row,dict(row,start="2024-01-01",end="2024-12-31")],"NetIncomeLoss":[row,dict(row,accn="0000000002-26-000002",form="10-K/A")]})
        self.assertEqual(len(valid),4)
        self.assertEqual(validate_accessions(valid),2)
        with self.assertRaisesRegex(ValueError,"conflicting_fact"):
            run({"Revenues":[row,dict(row,val=101)]})
        self.assertEqual(len(run({"Revenues":[row,row]})),1)

    def test_conflicting_refresh_retains_prior_bytes_and_receipt(self):
        from tempfile import TemporaryDirectory
        from datetime import datetime,timezone
        from unittest.mock import patch
        cik="0000000001"
        row={"start":"2025-01-01","end":"2025-12-31","filed":"2026-03-01","accn":"0000000002-26-000001","form":"10-K","val":100}
        def payload(tag,r):
            return {"cik":1,"facts":{"us-gaap":{tag:{"units":{"USD":[r]}}}}}
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            seeds=[{"cik":cik,"mic":"XNYS","identityStatus":"sec_ticker_exchange_association","id":"XNYS:TEST"}]
            with patch("sec_companyfacts.load_seeds",return_value=seeds):
                first=build(root=root,now=datetime(2026,12,8,tzinfo=timezone.utc),fetch=lambda *_:payload("Revenues",row),pause=lambda _:None,agent="fixture@example.invalid")
                dest=root/"data/sec-companyfacts"/(cik+".json")
                before=dest.read_bytes()
                second=build(root=root,now=datetime(2026,12,9,tzinfo=timezone.utc),fetch=lambda *_:payload("NetIncomeLoss",dict(row,form="10-K/A")),pause=lambda _:None,agent="fixture@example.invalid")
                self.assertEqual(dest.read_bytes(),before)
                self.assertEqual(second["issuers"][cik]["lastSuccess"],first["issuers"][cik]["lastSuccess"])
                self.assertEqual(second["issuers"][cik]["records"],1)
                self.assertEqual(second["issuers"][cik]["status"],"error:ValueError")
