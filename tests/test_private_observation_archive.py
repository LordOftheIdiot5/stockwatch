import datetime as dt
import json
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"scripts"))
import private_observation_archive as archive

STAMP="2026-11-17T20:07:26+00:00"
def row(**kwargs):
    return dict({"ticker":"WAWI.OL","name":"Wallenius Wilhelmsen","exchange":"Oslo","currency":"NOK","date":"2026-11-17","close":166.7,"priceStatus":"reported","priceObservedAt":STAMP,"spark":[10,20]},**kwargs)
class ArchiveTests(unittest.TestCase):
    def test_only_dated_reported_values(self):
        snapshot={"generated":STAMP,"companies":[row(),row(ticker="OLD",priceStatus="retained"),row(ticker="FUTURE",date="2026-11-18"),row(ticker="BAD",close=True),row(ticker="MISSING",date=None),row(ticker="OLD_STAMP",priceObservedAt="2026-11-16T20:00:00Z")]}
        out=archive.scanner_observations(snapshot)
        self.assertEqual(len(out),1)
        self.assertEqual(out[0]["date"],"2026-11-17")
        self.assertEqual(out[0]["close"],166.7)
        self.assertNotIn("spark",out[0])
        self.assertFalse(out[0]["officialClose"])
        with self.assertRaises(ValueError):
            archive.scanner_observations({"generated":STAMP,"companies":[row(),row()]})
    def test_permission_gate_and_partition(self):
        with tempfile.TemporaryDirectory() as temp:
            root=pathlib.Path(temp)
            (root/"data").mkdir()
            (root/"data/shipping-roro-traffic.json").write_text(json.dumps({"schemaVersion":1,"provider":"Eurostat","datasetCode":"mar_go_qmc","licenseUrl":"https://ec.europa.eu/eurostat/help/copyright-notice","series":[{"key":"example"}]}))
            now=dt.datetime(2026,11,18,tzinfo=dt.timezone.utc)
            with patch.object(archive,"verified_put",return_value="created") as put:
                status=archive.collect(object(),{},root=root,now=now)
                self.assertEqual(status[-1]["storageStatus"],"permission_pending")
                self.assertEqual(put.call_count,1)
                (root/"data/signals.json").write_text(json.dumps({"generated":STAMP,"companies":[row()]}))
                status=archive.collect(object(),{"STOCKWATCH_SCANNER_RETENTION_APPROVED":"true"},root=root,now=now)
                self.assertEqual(status[-1]["day"],"2026-11-17")
                self.assertTrue(put.call_args.args[2].startswith("observations/scanner-observations/2026-11-17/"))
                self.assertFalse(status[-1]["publicPublication"])
    def test_eligible_series_only(self):
        eia={"key":"eia:RBRTE","provider":"eia","sourceUrl":"https://www.eia.gov/opendata/","license":"EIA attribution","unit":"USD/barrel","history":[{"date":"2026-11-17","value":80}]}
        bls={**eia,"key":"fred:WPU1017","provider":"fred","sourceUrl":"https://fred.stlouisfed.org/series/WPU1017","license":"U.S. Bureau of Labor Statistics via FRED; public domain, citation requested","unit":"index 1982=100"}
        denied={**bls,"key":"fred:UNKNOWN"}
        spoof={**bls,"sourceUrl":"https://fred.stlouisfed.org.example.com/"}
        wti={**eia,"key":"eia:RWTC"}
        claimed={**eia,"license":"public domain"}
        out=archive.official_snapshot("official-energy-macro",{"generated":STAMP,"series":[eia,wti,claimed,bls,denied,spoof],"privateMetadata":"not archived"})
        self.assertEqual(out["series"],[bls])
        for row in (eia,wti,claimed):
            self.assertFalse(archive.eligible_series("official-energy-macro",row))
        self.assertNotIn("privateMetadata",out)
        with self.assertRaises(ValueError):
            archive.official_snapshot("official-energy-macro",{"series":[denied,eia,wti]})
    def test_reviewed_index_objects_and_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            root=pathlib.Path(temp);(root/"data").mkdir()
            ident="twse:TAIEX";fn,endpoint,source=archive.INDEX_FILES[ident]
            row={"date":"2026-11-19","close":100.0,"changePoints":1.0,"changePct":1.01}
            d={"key":ident,"endpoint":endpoint,"sourceUrl":source,"license":"Taiwan Open Government Data License 1.0; attribution required","licenseUrl":"https://data.gov.tw/en/license","name":"TAIEX","market":"Taiwan","provider":"TWSE","notice":"Dated observations","history":[row],"latest":row,"lastAttempt":"first"}
            p=root/"data"/fn;p.write_text(json.dumps(d))
            with patch.object(archive,"verified_put",return_value="created") as put:
                result=archive.archive_reviewed_snapshots(object(),root,"2026-11-20")
                self.assertEqual(result[0]["observations"],1)
                first=put.call_args.args[2]
                d["lastAttempt"]="second";p.write_text(json.dumps(d))
                archive.archive_reviewed_snapshots(object(),root,"2026-11-20")
                self.assertEqual(first,put.call_args.args[2])
            d["sourceUrl"]="https://example.com";p.write_text(json.dumps(d))
            with self.assertRaises(ValueError):list(archive.index_objects(root,"2026-11-20"))
    def test_live_esma_pointer_integrity(self):
        if not (archive.ROOT/"data/esma-equity-history/index.json").exists():self.skipTest("ESMA snapshot not present")
        raw,day=archive.esma_object(archive.ROOT,dt.date.today().isoformat())
        self.assertGreater(len(raw),0)
        self.assertTrue(archive.dated(day))
    def test_real_published_source_snapshots(self):
        for kind,filename in archive.OFFICIAL_FILES.items():
            with self.subTest(kind=kind):
                d=json.loads((archive.ROOT/"data"/filename).read_text(encoding="utf8"))
                result=archive.official_snapshot(kind,d)
                self.assertGreater(len(result["series"]),0)
                self.assertNotIn("identityCandidates",result)
                self.assertNotIn("publicShorts",result)
                self.assertNotIn("sources",result)
    def test_verified_remote_readback(self):
        import io
        from unittest.mock import Mock
        client=Mock()
        raw=b"retained observation"
        for status in ("created","already_present"):
            with patch.object(archive,"immutable_put",return_value=status):
                stream=io.BytesIO(raw)
                client.get_object.return_value={"Body":stream}
                self.assertEqual(archive.verified_put(client,raw,"test",{},"application/json"),status)
                self.assertTrue(stream.closed)
                client.get_object.assert_called_with(Bucket=archive.BUCKET,Key="test")
        for bad in (b"",b"x"*len(raw),raw+b"x"):
            with patch.object(archive,"immutable_put",return_value="already_present"):
                stream=io.BytesIO(bad)
                client.get_object.return_value={"Body":stream}
                with self.assertRaises(ValueError):
                    archive.verified_put(client,raw,"test",{},"application/json")
                self.assertTrue(stream.closed)
        with patch.object(archive,"immutable_put",side_effect=RuntimeError("write failed")):
            client.reset_mock()
            with self.assertRaises(RuntimeError):
                archive.verified_put(client,raw,"test",{},"application/json")
            client.get_object.assert_not_called()


class DiscoveryTests(unittest.TestCase):
    def test_calendar_and_fixed_hosts(self):
        html = b'<a href="/FondInnehavLista/download?filnamn=Fondinnehav_2026Q3_2026-12-03 13.39.zip">'
        url, end = archive.fund_release(html, dt.date(2026,12,22))
        self.assertEqual(end, "2026-09-30")
        self.assertTrue(url.startswith("https://www.fi.se/FondInnehavLista/"))
        for bad in (html.replace(b'Q3',b'Q4'),html.replace(b'12-03',b'12-24'),
                    html.replace(b'/Fond',b'//other/Fond'),html.replace(b'13.39',b'29.90'),
                    html.replace(b'2026Q3', b'2023Q3')):
            with self.assertRaises(ValueError):
                archive.fund_release(bad, dt.date(2026,12,22))
        for bad in ("http://www.fi.se/", url+"&go=anything", "https://filings.xbrl.org.evil/indexes/filings-2025.json"):
            with self.assertRaises(ValueError):
                archive.discovery_fetch(bad)

    def test_bounded_download(self):
        import subprocess
        for result in (b"payload302", b"0123456789200", b"503", b"200"):
            with patch("subprocess.check_output", return_value=result):
                with self.assertRaises(ValueError):
                    archive.discovery_fetch(archive.FI_PAGE, 8)
        with patch("subprocess.check_output", return_value=b"abc200") as run:
            self.assertEqual(archive.discovery_fetch(archive.FI_PAGE, 8), b"abc")
            self.assertNotIn("--location", run.call_args.args[0])
            self.assertIs(run.call_args.kwargs["stderr"],subprocess.DEVNULL)

    def test_readback_required(self):
        import io
        from unittest.mock import Mock
        client=Mock()
        value={"generation":10,"publicPublication":False}
        raw=archive.payload(value)
        with patch("private_observation_archive.immutable_put") as put:
            client.get_object.return_value={"Body":io.BytesIO(b"wrong")}
            with self.assertRaises(ValueError):
                archive.store_discovery(client, value, "2026-12-22")
            client.get_object.return_value={"Body":io.BytesIO(raw)}
            archive.store_discovery(client, value, "2026-12-22")
            self.assertIn("listing-identity/discovery/", put.call_args.args[2])
            self.assertEqual(put.call_args.args[3]["publicpublication"], "false")

    def test_complete_replay_and_partial_reporting(self):
        import listing_identity_r2
        directory, _, _ = listing_identity_r2.private_inputs(archive.ROOT)
        today=dt.date(2026,12,22)
        source=b'<a href="/FondInnehavLista/download?filnamn=Fondinnehav_2026Q3_2026-12-03 13.39.zip">'
        def fetch(url):
            return source if url==archive.FI_PAGE else b'{"private":"not for retention"}'
        def review(root,directory,history,*args,**kwargs):
            from company_history import research_backlog
            return research_backlog(directory,history)
        with patch("private_observation_archive.store_discovery") as save, \
                patch("relationship_discovery.swedish_funds",return_value=[dict(isin="none",period="2026-09-30")]), \
                patch("esef_filing_index.private_review",side_effect=review):
            self.assertEqual(archive.discover_private(None,archive.ROOT,today,fetch), "verified")
            obj=save.call_args.args[1]
            self.assertEqual(obj["generation"],directory["generation"])
            self.assertEqual(obj["sources"]["funds"]["period"],"2026-09-30")
            self.assertNotIn("not for retention",str(obj))
            self.assertTrue(all(x["reviewRequired"] for x in obj["issuers"].values()))
            save.side_effect=ValueError("not verified")
            with self.assertRaisesRegex(ValueError,"not verified"):
                archive.discover_private(None,archive.ROOT,today,fetch)

    def test_reviewed_secondary_preserves_source_and_never_promotes_holdings(self):
        import listing_identity_r2
        from relationship_discovery import ownership_index
        directory, records, _ = listing_identity_r2.private_inputs(archive.ROOT)
        grid = json.loads((archive.ROOT/"data/grid-listing-expansion-v1.json").read_bytes())["records"]
        classes = json.loads((archive.ROOT/"scripts/reviewed-share-classes.json").read_bytes())
        _, claims = ownership_index(directory["companies"], [*records, *grid], classes)
        self.assertEqual(claims["SE0015811955"], ("INVE-B.ST", "registry:XSTO:BBG000BG96K6"))
        self.assertEqual(claims["HRKODTPA0009"], ("grid:XZAG:KODT", "grid:XZAG:KODT2"))
        self.assertEqual(claims["SE0000171100"][1], "registry:XHEL:BBG006X0TY67")
        source = b'<a href="/FondInnehavLista/download?filnamn=Fondinnehav_2026Q3_2026-12-03 13.39.zip">'
        def fetch(url):
            if url == archive.FI_PAGE:
                return source
            if url.startswith("https://www.fi.se/"):
                return b"fixture"
            raise TimeoutError()
        fund = dict(period="2026-09-30", isin="SE0015811955", fundId="3", managerId="5",
                    fundName="Fixture", amount=10, portfolioWeight=2.3)
        with patch("private_observation_archive.store_discovery") as save, \
                patch("relationship_discovery.swedish_funds", return_value=[
                    fund, dict(fund, period="2026-06-30"), dict(fund, fundId="4", blocked=True)]):
            self.assertEqual(archive.discover_private(None, archive.ROOT, dt.date(2026,12,22), fetch), "partial")
        snapshot = save.call_args.args[1]
        self.assertFalse(snapshot["publicPublication"])
        self.assertEqual(len(snapshot["issuers"]), len(directory["companies"]))
        source = snapshot["sources"]["funds"]
        self.assertIn("2026Q3", source["url"])
        self.assertEqual(source["revisedOn"], "2026-12-03")
        self.assertEqual(len(source["sha256"]), 64)
        item, = [r for r in snapshot["issuers"]["INVE-B.ST"]["positions"] if r["kind"] == "fund_position"]
        self.assertEqual(item["listingId"], claims[fund["isin"]][1])
        self.assertEqual(item["period"], source["period"])
        self.assertTrue(item["reviewRequired"])
        self.assertNotIn("amount", item)
        self.assertNotIn("portfolioWeight", item)

    def test_missing_class_file_keeps_only_primary_matches_and_reports_partial(self):
        import listing_identity_r2
        from company_history import research_backlog
        directory, _, _ = listing_identity_r2.private_inputs(archive.ROOT)
        primary = next(c for c in directory["companies"] if c.get("isin") and len(c["listingIds"]) == 1)
        original = pathlib.Path.read_bytes
        def read(path):
            if path.name == "reviewed-share-classes.json":
                raise FileNotFoundError()
            return original(path)
        source = b'<a href="/FondInnehavLista/download?filnamn=Fondinnehav_2026Q3_2026-12-03 13.39.zip">'
        def fetch(url):
            return source if url == archive.FI_PAGE else b"{}"
        fund = dict(period="2026-09-30", isin="SE0015811955", fundId="3", managerId="5", fundName="Fixture")
        with patch.object(pathlib.Path, "read_bytes", read), \
                patch("private_observation_archive.store_discovery") as save, \
                patch("relationship_discovery.swedish_funds", return_value=[
                    fund, dict(fund, isin=primary["isin"])]), \
                patch("esef_filing_index.private_review", side_effect=lambda root, directory, history, *a, **kw:
                      research_backlog(directory, history)):
            result = archive.discover_private(None, archive.ROOT, dt.date(2026,12,22), fetch)
        snapshot = save.call_args.args[1]
        self.assertEqual(result, "partial")
        self.assertEqual(snapshot["sources"]["classes"]["status"], "unavailable")
        self.assertEqual(snapshot["sources"]["filings"]["status"], "ok")
        self.assertEqual(snapshot["sources"]["funds"]["status"], "ok")
        positions = [r for issuer in snapshot["issuers"].values() for r in issuer["positions"]
                     if r["kind"] == "fund_position"]
        self.assertEqual([r["isin"] for r in positions], [primary["isin"]])

    def test_schedule_and_log_isolation(self):
        import io,signal
        from contextlib import redirect_stdout,redirect_stderr
        env = dict(GITHUB_ACTIONS="true",GITHUB_REF="refs/heads/main",GITHUB_EVENT_NAME="schedule",
                   GITHUB_WORKFLOW_REF="LordOftheIdiot5/stockwatch/.github/workflows/private-observation-archive.yml@refs/heads/main")
        out, err = io.StringIO(), io.StringIO()
        with patch("private_observation_archive.discover_private",side_effect=RuntimeError("PRIVATE")) as run, \
                patch.object(signal,"signal"),patch.object(signal,"alarm",create=True), \
                patch.object(signal,"SIGALRM",14,create=True),redirect_stdout(out),redirect_stderr(err):
            for delta in (dict(GITHUB_REF="other"),dict(GITHUB_EVENT_NAME="pull_request"),
                          dict(GITHUB_EVENT_NAME="push"),dict(GITHUB_WORKFLOW_REF="other"),dict(GITHUB_ACTIONS="false")):
                archive.optional_discovery(None,dict(env,**delta))
            run.assert_not_called()
            for event in ("schedule","workflow_dispatch"):
                archive.optional_discovery(None,dict(env,GITHUB_EVENT_NAME=event))
            self.assertEqual(run.call_count,2)
            self.assertFalse(out.getvalue())
            self.assertNotIn("PRIVATE",err.getvalue())
            self.assertIn("unavailable",err.getvalue())

    def test_unavailable_sources_keep_directory_and_no_raw_inputs(self):
        import company_history
        import listing_identity_r2
        directory, _, _ = listing_identity_r2.private_inputs(archive.ROOT)
        with patch("private_observation_archive.store_discovery") as save:
            result = archive.discover_private(None, archive.ROOT, dt.date(2026,12,22),
                                              fetch=lambda url: (_ for _ in ()).throw(TimeoutError("SECRET")))
            self.assertIn("partial",result)
            obj=save.call_args.args[1]
            self.assertFalse(obj["publicPublication"])
            self.assertEqual(set(obj["issuers"]),{c["id"] for c in directory["companies"]})
            self.assertNotIn("SECRET",str(obj))
            self.assertNotIn('"headline"',json.dumps(obj))
            self.assertEqual(obj["sources"]["funds"]["status"],"unavailable")
            self.assertEqual(obj["sources"]["filings"]["status"],"unavailable")

class GlobalGateTests(unittest.TestCase):
    def test_only_main_private_runner_and_no_public_output(self):
        import io,signal
        from contextlib import redirect_stdout,redirect_stderr
        import private_observation_archive as worker
        env = dict(GITHUB_ACTIONS="true",GITHUB_REF="refs/heads/main",GITHUB_EVENT_NAME="schedule",
                   GITHUB_WORKFLOW_REF="LordOftheIdiot5/stockwatch/.github/workflows/private-observation-archive.yml@refs/heads/main")
        out, err = io.StringIO(), io.StringIO()
        with patch("listing_identity_r2.daily_review",side_effect=RuntimeError("PRIVATE")) as run, \
                patch.object(signal,"signal"),patch.object(signal,"alarm",create=True), \
                patch.object(signal,"SIGALRM",14,create=True),redirect_stdout(out),redirect_stderr(err):
            for delta in (dict(GITHUB_REF="other"),dict(GITHUB_EVENT_NAME="pull_request"),
                          dict(GITHUB_EVENT_NAME="push"),dict(GITHUB_WORKFLOW_REF="other")):
                worker.optional_global_review(None,dict(env,**delta))
            run.assert_not_called()
            worker.optional_global_review(None,env)
            run.assert_called_once()
            self.assertFalse(out.getvalue())
            self.assertNotIn("PRIVATE",err.getvalue())
            self.assertIn("unavailable",err.getvalue())

if __name__=="__main__":
    unittest.main()
