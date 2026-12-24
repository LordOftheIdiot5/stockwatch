import sys,unittest,copy,json,tempfile
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_sec_coverage_b03 as m
CIK="0000000001";ASOF=date(2026,12,8);STAMP="2026-12-07T00:00:00Z"
def fact(tag,value,start="2025-01-01",end="2025-12-31",filed="2026-02-01",acc="0000000001-26-000001",form="10-K"):
    f=dict(tag=tag,unit="USD",start=start,end=end,filed=filed,accession=acc,form=form,value=value,
        sourceUrl=f"https://www.sec.gov/Archives/edgar/data/1/{acc.replace('-','')}/{acc}-index.htm")
    return "|".join((tag,"USD",start or "",end,acc)),f
def fixture():
    records=dict(fact(t,v,start) for t,v,start in [
       ("Revenues",100,"2025-01-01"),("NetIncomeLoss",12,"2025-01-01"),
       ("NetCashProvidedByUsedInOperatingActivities",20,"2025-01-01"),
       ("PaymentsToAcquirePropertyPlantAndEquipment",5,"2025-01-01"),
       ("Assets",200,None),("StockholdersEquity",80,None)])
    return dict(cik=CIK,taxonomy="us-gaap",lastSuccess=STAMP,records=records)
def meta(d):
    return dict(records=len(d["records"]),lastSuccess=STAMP,listingIds=["XNYS:TEST"],status="ok",path=f"data/sec-companyfacts/{CIK}.json")
def check(d):
    return m.availability(CIK,meta(d),d,ASOF)
class Tests(unittest.TestCase):
    def test_complete_metadata_only(self):
        r=check(fixture());self.assertEqual(r["sixFieldIntervals"],1);self.assertEqual(r["nonOverlappingSixFieldIntervals"],1)
        self.assertEqual(r["latestMissing"],[]);self.assertFalse(r["valuationReady"])
        self.assertNotIn("value",r["periods"][0]["lineage"]["revenue"])
    def test_conflict_and_revision(self):
        d=fixture();d["records"].update([fact("SalesRevenueNet",101)])
        r=check(d);self.assertEqual(r["latestMissing"],["revenue"]);self.assertEqual(r["periods"][0]["conflicts"],["revenue"])
        d["records"].update([fact("Revenues",103,filed="2026-03-01",acc="0000000001-26-000002")])
        self.assertEqual(check(d)["sixFieldIntervals"],1)
    def test_future_and_quarter_excluded(self):
        d=fixture();d["records"].update([fact("Revenues",1,start="2026-01-01",end="2026-03-31",filed="2026-05-01",form="10-Q"),fact("Revenues",2,start="2026-01-01",end="2026-12-31",filed="2027-02-01",acc="0000000001-27-000001")])
        self.assertEqual(check(d)["annualIntervals"],1)
    def test_overlap(self):
        d=fixture();d["records"].update([fact("Revenues",100,start="2025-01-02")])
        r=check(d);self.assertEqual(r["annualIntervals"],2);self.assertEqual(r["nonOverlappingSixFieldIntervals"],0);self.assertTrue(r["latestIntervalAmbiguous"])
    def test_index_and_provenance(self):
        d=fixture();bad=meta(d);bad["records"]+=1
        with self.assertRaises(ValueError):m.availability(CIK,bad,d,ASOF)
        next(iter(d["records"].values()))["sourceUrl"]="https://example.com"
        with self.assertRaises(ValueError):check(d)
    def test_snapshot_and_unavailable(self):
        d=fixture()
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);base=root/"data/sec-companyfacts";base.mkdir(parents=True)
            (base/(CIK+".json")).write_text(json.dumps(d))
            idx={"schemaVersion":1,"lastAttempt":STAMP,"issuers":{CIK:meta(d),"0000000002":{"listingIds":["XNYS:OTHER"],"records":0,"path":None,"status":"unavailable"}}}
            (base/"index.json").write_text(json.dumps(idx));r=m.audit(root,ASOF)
            self.assertEqual(r["summary"]["readIssuers"],1);self.assertEqual(r["summary"]["unavailableIssuers"],1)
            self.assertEqual(r["summary"]["latestMissing"]["capex"],1)
            idx["issuers"]["0000000002"]["listingIds"]=["XNYS:TEST"]
            (base/"index.json").write_text(json.dumps(idx))
            with self.assertRaises(ValueError):m.audit(root,ASOF)
if __name__=="__main__":unittest.main()
