import unittest,sys,json,hashlib
from datetime import date,datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from nordl_briefing_coverage import collect,render,HOSTS
class CoverageTest(unittest.TestCase):
    def fixtures(self):
        f={}
        for kind,h in HOSTS.items():
            fields={"records":17,"organizations":17,"financialEnforcement":3} if kind=="sentinel" else {"records":166,"marketMappings":156}
            data={"version":"test",**{k:[{}]*n for k,n in fields.items()}}
            raw=json.dumps(data).encode();f[h+"data.json"]=raw
            keys={"records":"records","organizations":"organizations","financialEnforcement":"financial_enforcement","marketMappings":"market_mappings"}
            f[h+"api/storage"]={"kind":kind,"storage":"cloudflare-d1","status":"ok","version":"test","documents":[{"path":"data.json","sha256":hashlib.sha256(raw).hexdigest()}],"counts":{keys[k]:n for k,n in fields.items()},"retainedReleases":1,"marketObservations":5981,"marketCandles":5981,"marketCollector":"not-enabled"}
            f[h+"api/source-monitor"]={"status":"not-run"}
        h=HOSTS["sentinel"];p={"retrievedAt":"2026-12-04T00:00:00Z","sourceUpdated":"2026-11-11","rows":[{"code":str(i%186)} for i in range(1790)]};f[h+"national-statistics.json"]=p;f[h+"api/national-statistics"]={"status":"ok","retainedSnapshots":1,"observations":1790,"countries":186,"retrievedAt":p["retrievedAt"],"sourceUpdated":p["sourceUpdated"]}
        h=HOSTS["crypto"];p={"commit":"test","rows":[{"cc":str(i),"entries":14,"future":0} for i in range(30)],"totalEntries":420,"futureEntries":0,"lastDataUpdate":"2026-12-03"};f[h+"mica-country.json"]=p;f[h+"api/mica-country"]={**p,"status":"ok","retainedSnapshots":1}
        return f
    def run_report(self,f):
        return collect(lambda url,limit:f[url] if isinstance(f[url],bytes) else json.dumps(f[url]).encode(),date(2026,12,4),datetime(2026,12,4,12,tzinfo=timezone.utc))
    def test_exact_counts_and_labels(self):
        r=self.run_report(self.fixtures());self.assertEqual(r["platforms"]["crypto"]["metrics"]["micaRegisterEntries"],420);self.assertEqual(r["platforms"]["sentinel"]["metrics"]["nationalAnnualObservations"],1790);self.assertIn("not active licences",render(r));self.assertIn("no weekly changes inferred",render(r))
    def test_hash_mismatch_withholds_counts(self):
        f=self.fixtures();f[HOSTS["sentinel"]+"api/storage"]["documents"][0]["sha256"]="wrong"
        r=self.run_report(f);self.assertEqual(r["platforms"]["sentinel"]["status"],"unavailable");self.assertNotIn("metrics",r["platforms"]["sentinel"])
    def test_mica_mismatch_withholds_counts(self):
        f=self.fixtures();f[HOSTS["crypto"]+"api/mica-country"]["totalEntries"]=419
        self.assertEqual(self.run_report(f)["platforms"]["crypto"]["status"],"unavailable")
    def test_warning_not_legal_change(self):
        f=self.fixtures();f[HOSTS["crypto"]+"api/source-monitor"]={"status":"ok","retainedRuns":1,"checkedAt":"2026-12-04T10:00:00Z","rows":[{"id":str(i),"status":"changed"} for i in range(3)]}
        self.assertIn("not verified legal changes",render(self.run_report(f)))
    def test_no_retroactive_snapshot(self):
        with self.assertRaises(ValueError):collect(None,date(2026,12,3),datetime(2026,12,4,tzinfo=timezone.utc))
