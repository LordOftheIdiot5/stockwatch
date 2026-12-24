import sys,json,unittest,copy,hashlib
from pathlib import Path
from datetime import datetime,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from nordl_intelligence_health import audit,HOSTS
class IntelligenceHealthTests(unittest.TestCase):
    def fixture(self):
        dates="2026-12-04T00:00:00Z";d={}
        for k in HOSTS:
            data={"kind":k,"version":"test","records":[{}]*(17 if k=="sentinel" else 166)}
            if k=="sentinel":data.update(organizations=[{}]*7,organizationEvidence=[{}]*2)
            else:data.update(marketMappings=[{}]*156,jurisdictionResearch=[{}]*11)
            counts={x:len(data[y]) for x,y in ([("records","records"),("organizations","organizations"),("organization_evidence","organizationEvidence")] if k=="sentinel" else [("records","records"),("market_mappings","marketMappings"),("jurisdiction_research","jurisdictionResearch")])}
            d[k,"data.json"]=data
            d[k,"api/storage"]={"kind":k,"status":"ok","storage":"cloudflare-d1","version":"test","retainedReleases":2,"documents":[{"path":"data.json","sha256":hashlib.sha256(json.dumps(data).encode()).hexdigest()}],"counts":counts,"marketObservations":5981,"marketCandles":5981,"marketCollector":"not-enabled"}
            p={"schema":1,"checkedAt":dates,"rows":[{"id":str(i),"status":"unchanged","http":200} for i in range(3)]}
            d[k,"source-monitor.json"]=p
            d[k,"api/source-monitor"]={**copy.deepcopy(p),"status":"ok","retainedRuns":1,"reportId":hashlib.sha256(json.dumps(p,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()}
            if k=="crypto":d[k,"api/health"]={"service":"nordl-crypto","status":"ok","version":"test"}
        rows=[{"code":str(i%186)} for i in range(1790)]
        d["sentinel","national-statistics.json"]={"retrievedAt":dates,"rows":rows}
        d["sentinel","api/national-statistics"]={"status":"ok","retainedSnapshots":1,"retrievedAt":dates,"sourceUpdated":"2026-11-11","observations":1790,"countries":186}
        rows=[{"cc":str(i),"entries":14,"future":0} for i in range(30)]
        p={"commit":"test","rows":rows,"totalEntries":420,"futureEntries":0,"lastDataUpdate":"2026-12-03","generatedAt":dates}
        d["crypto","mica-country.json"]=p;d["crypto","api/mica-country"]={**copy.deepcopy(p),"status":"ok","retainedSnapshots":1}
        return d
    def run_audit(self,d):
        def get(url):
            for k,host in HOSTS.items():
                if url.startswith(host):return json.dumps(d[k,url.removeprefix(host)]),{}
            raise ValueError("Unexpected URL")
        return audit(get,datetime(2026,12,4,12,tzinfo=timezone.utc))
    def test_sentinel_blocked_is_distinct_from_unavailable(self):
        d=self.fixture()
        rows=d["sentinel","source-monitor.json"]["rows"]
        rows[0].update(status="blocked",http=403)
        rows[1].update(status="unavailable",http=503)
        self.sync_monitor(d,"sentinel")
        report=self.run_audit(d)
        self.assertEqual(report["status"],"degraded")
        metrics=report["metrics"]["sentinel"]
        self.assertEqual((metrics["sourcesBlocked"],metrics["sourcesUnavailable"]),(1,1))
        self.assertEqual({i["code"] for i in report["issues"]},{"sentinel_source_monitor_blocked","sentinel_source_monitor_failures"})
        self.assertTrue(all(i["severity"]=="warning" for i in report["issues"]))

    def test_blocked_requires_sentinel_403_and_unknowns_still_fail(self):
        for kind,status,http in [("sentinel","blocked",200),("sentinel","blocked",None),
                                 ("sentinel","unexpected",403),("crypto","blocked",403)]:
            with self.subTest(kind=kind,status=status,http=http):
                d=self.fixture()
                d[kind,"source-monitor.json"]["rows"][0].update(status=status,http=http)
                self.sync_monitor(d,kind)
                self.assertEqual(self.run_audit(d)["status"],"critical")

    def test_baselines_and_known_gap(self):
        a=self.run_audit(self.fixture());self.assertEqual(a["status"],"ok");self.assertEqual(len(a["checks"]),7);self.assertIn("knownCoverageGap",a["metrics"]["crypto"])
    def test_regression_detected(self):
        d=self.fixture();d["crypto","api/storage"]["marketCandles"]=5980
        a=self.run_audit(d);self.assertEqual(a["status"],"critical");self.assertIn("crypto_d1",[i["code"] for i in a["issues"]])
    def test_version_mismatch_and_mica_mismatch(self):
        d=self.fixture();d["sentinel","api/storage"]["version"]="old";d["crypto","api/mica-country"]["totalEntries"]=419
        a=self.run_audit(d);self.assertEqual(a["status"],"critical");self.assertEqual({i["code"] for i in a["issues"]},{"sentinel_d1","crypto_structured_dataset"})
    def test_pending_and_failed_source_warning(self):
        d=self.fixture();d["sentinel","api/source-monitor"]={"status":"not-run"};d["sentinel","source-monitor.json"]={"status":"not-run"};d["crypto","source-monitor.json"]["rows"][0]["status"]="unavailable";self.sync_monitor(d,"crypto")
        a=self.run_audit(d);self.assertEqual(a["status"],"degraded");self.assertEqual(len(a["issues"]),2)
    def test_stale_monitor_warning(self):
        d=self.fixture();d["sentinel","source-monitor.json"]["checkedAt"]="2026-11-20T00:00:00Z";self.sync_monitor(d,"sentinel");a=self.run_audit(d);self.assertIn("sentinel_source_monitor_stale",[i["code"] for i in a["issues"]])

    def test_hash_detects_same_version_stale_archive(self):
        d=self.fixture();d["sentinel","data.json"]["other"]="changed"
        a=self.run_audit(d);self.assertEqual(a["status"],"critical");self.assertIn("sentinel_d1",[i["code"] for i in a["issues"]])

    def sync_monitor(self,d,kind):
        p=d[kind,"source-monitor.json"]
        d[kind,"api/source-monitor"]={**copy.deepcopy(p),"status":"ok","retainedRuns":1,"reportId":hashlib.sha256(json.dumps(p,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()}
    def test_worker_stale_independent_of_archive(self):
        d=self.fixture();d["crypto","api/health"]["version"]="old"
        a=self.run_audit(d)
        self.assertEqual(a["status"],"critical")
        self.assertEqual({i["code"] for i in a["issues"]},{"crypto_worker_cutover"})
        self.assertEqual(a["metrics"]["crypto"]["staticVersion"],"test")
        self.assertEqual(a["metrics"]["crypto"]["workerVersion"],"old")
    def test_monitor_mismatch_detected(self):
        d=self.fixture();d["sentinel","source-monitor.json"]["rows"][0]["status"]="changed"
        a=self.run_audit(d)
        self.assertEqual(a["status"],"critical")
        self.assertIn("sentinel_source_monitor",{i["code"] for i in a["issues"]})
        self.assertNotEqual(a["metrics"]["sentinel"]["staticMonitorHash"],a["metrics"]["sentinel"]["archiveMonitorHash"])
    def test_monitor_503_preserves_static_evidence(self):
        from urllib.error import HTTPError
        d=self.fixture()
        def get(url):
            for k,host in HOSTS.items():
                if url.startswith(host):
                    path=url.removeprefix(host)
                    if k=="sentinel" and path=="api/source-monitor":raise HTTPError(url,503,"unavailable",{},None)
                    return json.dumps(d[k,path]),{}
            raise ValueError("Unexpected URL")
        a=audit(get,datetime(2026,12,4,12,tzinfo=timezone.utc))
        self.assertEqual(a["metrics"]["sentinel"]["monitorHttp"],503)
        self.assertEqual(a["metrics"]["sentinel"]["staticMonitorRows"],3)
        self.assertEqual(a["status"],"critical")
        self.assertEqual(len(a["checks"]),7)
