import sys,unittest,json,tempfile
from pathlib import Path
from datetime import datetime,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from production_health import audit,BASE,API
class HealthTests(unittest.TestCase):
    def run_fixture(self,drop=False,noindex=False,now=None,**kwargs):
        rows=[{"id":str(i),"group":"monitored" if i<139 else "target","priceStatus":"scanner" if i<(151 if drop else 152) and not(drop and i==0) else "missing"} for i in range(500)]
        n=sum(r["priceStatus"]!="missing" for r in rows)
        def get(url):
            p=url.removeprefix(BASE)
            if url==API:return json.dumps({"status":"ok","storage":"d1","articles":1640}),{}
            if p=="robots.txt":return "User-agent: *\nSitemap: "+BASE+"sitemap.xml",{}
            if p=="sitemap.xml":return "<urlset>"+"".join("<url><loc>"+BASE+x+"</loc></url>" for x in [""]+[str(i) for i in range(16)])+"</urlset>",{}
            if p=="data/listing-coverage-v1.json":return json.dumps({"summary":{"listings":500,"priced":n,"missingPrice":500-n},"records":rows}),{}
            if p=="data/signals.json":return json.dumps({"generated":"2026-11-19T21:00:00Z","companies":[{}]*139}),{}
            if p=="data/source-health.json":return json.dumps({"priceFreshness":{"status":"coverage_ok"}}),{}
            return '<html><head><link rel="canonical" href="'+BASE+p.split("?")[0]+'"></head><body>Company research</body></html>',{"x-robots-tag":"noindex"} if noindex else {}
        return audit(get,now or datetime(2026,11,19,22,tzinfo=timezone.utc),**kwargs)
    def test_known_gap_not_incident(self):
        d=self.run_fixture();self.assertEqual(d["status"],"ok");self.assertEqual(d["metrics"]["knownPriceGap"],348)
    def test_loss_of_prices_incident(self):
        d=self.run_fixture(drop=True);self.assertEqual(d["status"],"critical");self.assertIn("monitored_price_missing",[x["code"] for x in d["issues"]])
    def test_http_noindex_detected(self):
        self.assertEqual(self.run_fixture(noindex=True)["status"],"critical")

    def test_overdue_weekday_scan_warns_even_if_pages_load(self):
        d=self.run_fixture(now=datetime(2026,11,20,11,tzinfo=timezone.utc))
        self.assertEqual(d["status"],"degraded")
        self.assertIn("market_scan_overdue",[x["code"] for x in d["issues"]])
    def test_weekend_refresh_warning_after_coverage_window(self):
        d=self.run_fixture(now=datetime(2026,11,21,18,tzinfo=timezone.utc))
        self.assertEqual(d["status"],"degraded")
        self.assertIn("weekend_scan_overdue",[x["code"] for x in d["issues"]])
    def test_overnight_snapshot_not_falsely_overdue(self):
        d=self.run_fixture(now=datetime(2026,11,20,2,tzinfo=timezone.utc))
        self.assertNotIn("market_scan_overdue",[x["code"] for x in d["issues"]])

    def mapping_fixture(self,root,missing=False,mismatch=False):
        folder=Path(root)/"data/gleif-isin-lei"
        folder.mkdir(parents=True)
        date="2026-11-19"
        digest="a"*64
        name=date+"-"+digest[:16]+".json"
        counts={"matchedISINs":17,"ambiguousISINs":0,"eligibleISINs":18}
        idx={"schemaVersion":1,"status":"ok","lastSuccess":"2026-11-19T21:00:00Z","sourceDate":date,
             "snapshot":"data/gleif-isin-lei/"+name,**counts}
        snap={"schemaVersion":1,"source":"ANNA/GLEIF","sourceDate":date,"sha256":digest,**counts,
              "records":[{"isin":str(i),"status":"matched" if i<17 else "unmatched"} for i in range(18)]}
        if mismatch:snap["matchedISINs"]=16
        (folder/"index.json").write_text(json.dumps(idx),encoding="utf-8")
        if not missing:(folder/name).write_text(json.dumps(snap),encoding="utf-8")
    def test_internal_gleif_not_a_public_endpoint(self):
        with tempfile.TemporaryDirectory() as d:
            self.mapping_fixture(d)
            result=self.run_fixture(require_gleif=True,local_root=Path(d))
            self.assertEqual(result["status"],"ok")
            self.assertEqual(result["metrics"]["gleifMatched"],17)
            self.assertIn({"id":"gleif_internal_snapshot","ok":True},result["checks"])
            self.assertNotIn("gleif_index",[x["id"] for x in result["checks"]])
    def test_internal_gleif_missing_or_inconsistent_is_critical(self):
        for kw in ({"missing":True},{"mismatch":True}):
            with self.subTest(kw=kw),tempfile.TemporaryDirectory() as d:
                self.mapping_fixture(d,**kw)
                result=self.run_fixture(require_gleif=True,local_root=Path(d))
                self.assertEqual(result["status"],"critical")
                self.assertIn("gleif_internal_snapshot",[x["code"] for x in result["issues"]])
    def test_internal_gleif_retained_age_warns(self):
        with tempfile.TemporaryDirectory() as d:
            self.mapping_fixture(d)
            result=self.run_fixture(require_gleif=True,local_root=Path(d),now=datetime(2026,11,23,2,tzinfo=timezone.utc))
            self.assertIn("gleif_refresh",[x["code"] for x in result["issues"]])

    def test_pull_requests_do_not_probe_production_or_publish_diagnostics(self):
        workflow=(Path(__file__).resolve().parents[1]/".github/workflows/production-health.yml").read_text(encoding="utf-8")
        guard="        if: github.event_name != 'pull_request'"
        for name in ("Check actual public production endpoints","Check Sentinel and Crypto permanent dataset health","Install browser monitor","Check rendered Energy, Stockwatch and Leivro functions","Save diagnostics","Flag production failure"):
            step=workflow.split("      - name: "+name+"\n",1)[1].split("\n      - ",1)[0]
            self.assertIn(guard,step.splitlines(),name)
        self.assertIn("    - cron: '17 * * * *'",workflow)
        self.assertIn("  workflow_dispatch:",workflow)
        self.assertIn("    workflows: ['Deploy dashboard']",workflow)
        self.assertIn("github.event.workflow_run.conclusion == 'success'",workflow)
        self.assertIn("python -m unittest discover -s tests -p 'test_production_health.py' -v",workflow)
        self.assertIn("python -m unittest discover -s tests -p 'test_nordl_intelligence_health.py' -v",workflow)

from browser_health_n58 import check_inventory,viewport_failure,grouped_issues,open_generation,check_generation,generation_total
from unittest.mock import MagicMock


class RenewablesChecks(unittest.TestCase):
    def page(self,opened=False):
        page=MagicMock()
        controls={}
        page.locator.side_effect=lambda selector:controls.setdefault(selector,MagicMock())
        inventory=page.locator("#renew-inventory[open]")
        inventory.count.return_value=int(opened)
        click=page.locator("#renew-inventory > summary").click
        click.side_effect=lambda **kw:setattr(inventory.count,"return_value",1)
        def ready(*args,**kw):
            self.assertEqual(inventory.count(),1)
            self.assertEqual(kw["timeout"],20000)
        page.wait_for_function.side_effect=ready
        page.evaluate.return_value={"schema_version":1,"sources":[
            {"id":name,"release":"r1","scope":"local","rows":[{"technology":t,"records":7} for t in ("Solar","Wind")]}
            for name in ("wri","eia","repd")]}
        page.locator("#enNav a[href='solar-wind.html'][aria-current='page']").count.return_value=1
        page.locator("#renew-chart .renew-bar").count.return_value=1
        page.locator("#renew-rows tr").count.return_value=1
        page.locator("#renew-kpis article").first.locator("strong").inner_text.return_value="7"
        page.locator("#renew-stage").input_value.return_value="operating"
        page.locator("#enMenu").get_attribute.return_value="true"
        return page

    def test_inventory_must_open_before_six_source_matches(self):
        for width in (390,1440):
            for opened in (False,True):
                page=self.page(opened)
                info={}
                check_inventory(page,width,info,{})
                self.assertEqual(len(info["sourceCounts"]),6)
                self.assertEqual(page.locator("#renew-inventory > summary").click.call_count,int(not opened))
                self.assertEqual(page.locator("#enMenu").click.call_count,int(width==390))

    def test_failed_inventory_steps(self):
        for step,exc in (("inventory-open",AssertionError),("inventory-ready",TimeoutError),
                         ("inventory-validate",OSError),("inventory-validate",AssertionError),
                         ("inventory-controls",AssertionError)):
            page=self.page()
            if step=="inventory-open":page.locator("#renew-inventory > summary").click.side_effect=None
            elif step=="inventory-ready":page.wait_for_function.side_effect=TimeoutError()
            elif exc is OSError:page.evaluate.side_effect=OSError()
            elif step=="inventory-validate":page.evaluate.return_value["sources"].pop()
            else:page.locator("#renew-rows tr").count.return_value=0
            diag={}
            with self.assertRaises(exc):check_inventory(page,390,{},diag)
            self.assertEqual(diag["stage"],step)

    def test_failed_widths_and_script_errors_are_preserved_without_raw_messages(self):
        issues=[]
        for width,error in ((1440,TimeoutError("secret")), (390,None)):
            diag=viewport_failure({"width":width,"stage":"inventory-ready"},
                {"solar-wind-v1.json":MagicMock(status=503)},["secret"],error)
            self.assertEqual(diag["inventoryHttp"],503)
            self.assertEqual(diag["jsErrors"],1)
            self.assertEqual(diag["reason"],"timeout" if error else "javascript")
            self.assertNotIn("secret",json.dumps(diag))
            issues.append(dict(code="energy-renewables_render",message=str(width)))
        self.assertEqual(grouped_issues(issues)[0]["message"],"1440 / 390")


class GenerationPanelTests(unittest.TestCase):
    def test_generation_opens_once_before_waiting(self):
        for opened in (True, False):
            page = MagicMock()
            controls = {}
            page.locator.side_effect = lambda key: controls.setdefault(key, MagicMock())
            panel = page.locator("#renew-generation[open]")
            panel.count.return_value = int(opened)
            click = page.locator("#renew-generation > summary").click
            click.side_effect = lambda **kw: setattr(panel.count, "return_value", 1)
            page.wait_for_function.side_effect = lambda *a, **kw: self.assertEqual(panel.count(), 1)
            diagnostic = {}
            open_generation(page, diagnostic)
            self.assertEqual(click.call_count, int(not opened))
            page.wait_for_function.assert_called_once()
            self.assertEqual(diagnostic["stage"], "generation-ready")

    def test_failed_generation_does_not_pass(self):
        page = MagicMock()
        panel = page.locator.return_value
        panel.count.return_value = 0
        diagnostic = {}
        with self.assertRaises(AssertionError):
            open_generation(page, diagnostic)
        self.assertEqual(diagnostic["stage"], "generation-open")
        panel.count.return_value = 1
        page.wait_for_function.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            open_generation(page, diagnostic)
        self.assertEqual(diagnostic["stage"], "generation-ready")
        page.wait_for_function.side_effect = None
        with self.assertRaises(TimeoutError):
            page.wait_for_event.side_effect = TimeoutError()
            check_generation(page, {}, 390, None, diagnostic)
        self.assertEqual(diagnostic["stage"], "generation-sources")
        bad = MagicMock(ok=False)
        with self.assertRaisesRegex(AssertionError, "Generation input unavailable"):
            check_generation(page, {"energinet-v1.json":bad}, 1440, None, diagnostic)

    def test_daily_total_units_and_missing_hours(self):
        self.assertEqual(generation_total([]), "Nothing reported")
        self.assertEqual(generation_total([0]*23), "Incomplete")
        for total, label in [(0,"0 MWh"),(999.5,"1,000 MWh"),(-3.5,"-3 MWh"),
                             (-0.2,"-0 MWh"),(1000,"1.0 GWh"),(1050,"1.1 GWh"),
                             (-1050,"-1.1 GWh"),(1234567,"1,234.6 GWh")]:
            self.assertEqual(generation_total([total]+[0]*23), label)
