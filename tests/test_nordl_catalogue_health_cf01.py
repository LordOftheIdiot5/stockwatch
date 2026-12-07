import sys,unittest,json
from pathlib import Path
from datetime import datetime,timezone,timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_catalogue_health_cf01 as m
NOW=datetime(2026,12,7,23,30,tzinfo=timezone.utc)
def fixture():
    return {"generated":NOW.isoformat(),"status":"degraded","checks":[{"id":s,"ok":True} for s in ("sec_index","d1","coverage","crypto_d1","crypto_structured_dataset","sentinel_structured_dataset")],
    "metrics":{"secFinancialFacts":33275,"d1Articles":4439,"priced":152,"listings":521,"missingPrice":369,"sentinelCrypto":{"crypto":{"marketObservations":5981,"marketCandles":5981,"marketCollector":"not-enabled","micaRegisterEntries":420,"micaSourceDate":"2026-12-03"},"sentinel":{"nationalObservations":1790,"reportingEconomies":186,"statisticsSourceUpdated":"2026-11-11"}}}}
class Projection(unittest.TestCase):
    def test_exact_metrics_and_unknowns(self):
        out=m.project(fixture(),NOW);rows={r["id"]:r for r in out["datasets"]}
        self.assertEqual(len(rows),8);self.assertEqual(rows["sec-financial-facts"]["count"],33275)
        self.assertEqual(rows["local-listing-inventory"]["count"],152)
        self.assertEqual(rows["local-listing-inventory"]["coverageScope"],"local_inventory_only_not_combined")
        self.assertEqual(rows["market-candles"]["collectorState"],"not-enabled")
        self.assertEqual(rows["mica-register"]["sourceDate"],"2026-12-03")
        self.assertTrue(all(r["historicalRange"] is None for r in rows.values()))
        self.assertEqual([p["id"] for p in out["projects"] if p["coverageStatus"]=="live_dataset_counts_unverified"],["energy","leivro"])
        self.assertFalse(out["publicPublication"])
    def test_failed_checks_and_bad_counts_not_promoted(self):
        doc=fixture();doc["checks"].append({"id":"crypto_d1","ok":False});doc["metrics"]["d1Articles"]=True;doc["metrics"]["missingPrice"]=0
        rows={r["id"]:r for r in m.project(doc,NOW)["datasets"]}
        for k in ("market-observations","market-candles","news-archive","local-listing-inventory"):self.assertIsNone(rows[k]["count"])
        self.assertEqual(rows["market-candles"]["collectorState"],"unverified")
    def test_no_raw_report_or_unknown_fields(self):
        doc=fixture();doc["metrics"]["private"]="secret value";doc["issues"]=[{"message":"secret error"}]
        doc["metrics"]["sentinelCrypto"]["crypto"]["micaSourceDate"]="2027-01-01"
        out=m.project(doc,NOW);self.assertNotIn("secret",json.dumps(out))
        self.assertIsNone(next(r for r in out["datasets"] if r["id"]=="mica-register")["sourceDate"])
    def test_stale_and_future_reports(self):
        for delta in (timedelta(hours=4),timedelta(minutes=-6)):
            with self.assertRaises(ValueError):m.project(fixture(),NOW+delta)
if __name__=="__main__":unittest.main()
