import sys,unittest
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_usage_guard_cf02 as m
class Guard(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,16,tzinfo=timezone.utc)
        self.s={"scope":"entire_cloudflare_account","plan":"workers_paid","cycle_start":"2026-12-01T00:00:00Z","cycle_end":"2027-01-01T00:00:00Z","as_of":"2026-12-16T00:00:00Z","meters":dict.fromkeys(m.LIMITS,0)}
        self.p=dict.fromkeys(m.LIMITS,0)
    def test_allowed_and_projected(self):
        self.s["meters"]["worker_requests"]=1000000
        r=m.evaluate(self.s,self.p,self.now)
        self.assertEqual(r["decision"],"allow_candidate")
        self.assertFalse(r["productionEnforcement"])
        self.assertGreater(r["meters"]["worker_requests"]["projectedWithProposal"],2000000)
    def test_cpu_and_storage_stop(self):
        for k in ("worker_cpu_ms","d1_storage_gb","r2_class_a","observability_ingest_gb"):
            p=self.p.copy();p[k]=m.LIMITS[k]*.8
            self.assertEqual(m.evaluate(self.s,p,self.now)["decision"],"block_optional_expansion")
    def test_thresholds(self):
        for f,status in ((.6,"review_required"),(.75,"block_optional_expansion"),(.8,"block_optional_expansion")):
            p=self.p.copy();p["d1_rows_read"]=m.LIMITS["d1_rows_read"]*f
            self.assertEqual(m.evaluate(self.s,p,self.now)["decision"],status)
    def test_missing_stale_invalid(self):
        p=self.p.copy();del p["worker_cpu_ms"]
        with self.assertRaises(ValueError):m.evaluate(self.s,p,self.now)
        p=self.p.copy();p["worker_cpu_ms"]=-1
        with self.assertRaises(ValueError):m.evaluate(self.s,p,self.now)
        self.s["as_of"]="2026-12-14T00:00:00Z"
        with self.assertRaises(ValueError):m.evaluate(self.s,self.p,self.now)
    def test_scope_and_period(self):
        self.s["scope"]="stockwatch_only"
        with self.assertRaises(ValueError):m.evaluate(self.s,self.p,self.now)
if __name__=="__main__":unittest.main()
