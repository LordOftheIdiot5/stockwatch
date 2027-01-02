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
                self.assertEqual(status[-1]["records"],1)
                sample = dict(generated=STAMP,companies=[row(),row(ticker="B"),row(ticker="C",date="2026-11-16"),
                              row(ticker="D",priceStatus="retained")])
                (root/"data/signals.json").write_text(json.dumps(sample))
                env = {"STOCKWATCH_SCANNER_RETENTION_APPROVED":"true"}
                def replay():
                    return [r for r in archive.collect(object(),env,root=root,now=now)
                            if r["dataset"]=="scanner-observations"]
                partitions = replay()
                self.assertEqual([(r["day"],r["records"]) for r in partitions],[("2026-11-16",1),("2026-11-17",2)])
                self.assertEqual(partitions,replay())
                (root/"data/signals.json").write_text(json.dumps(dict(generated=STAMP,companies=[])))
                self.assertEqual(replay(),[dict(dataset="scanner-observations",storageStatus="no_valid_observations",
                                                publicPublication=False)])

    def test_no_count_before_verified_partition_readback(self):
        day = "2026-11-17"
        obj = dict(observationDate=day, records=[row()])
        with patch.object(archive,"verified_put",side_effect=ValueError("readback failed")) as put:
            for records in ([],[row(date="2026-11-16")]):
                with self.assertRaises(ValueError):
                    archive.archive_dataset(None,"scanner-observations",dict(obj,records=records),day)
            put.assert_not_called()
            with self.assertRaisesRegex(ValueError,"readback failed"):
                archive.archive_dataset(None,"scanner-observations",obj,day)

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


class StoredEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from listing_identity_r2 import private_inputs
        cls.directory, cls.listings, _ = private_inputs(archive.ROOT)
        cls.data = archive.ROOT / "data"
        cls.raw = (cls.data / "fundamentals-esef-v1.json").read_bytes()
        cls.doc = json.loads(cls.raw)
        cls.index = json.loads((cls.data / "news-store/index.json").read_bytes())
        cls.today = max(archive._evidence_time(d["generated"]).date()
                        for d in (cls.doc, cls.index)).isoformat()

    def commercial(self):
        return archive.commercial_snapshot(self.directory, self.listings, self.data, self.today)

    def test_filing_inventory_and_cutoff(self):
        import hashlib
        from financial_history import esef_history_coverage
        with patch("financial_history.esef_history_coverage", wraps=esef_history_coverage) as audit:
            rows, result = archive.annual_history_evidence(self.raw, self.today)
        audit.assert_called_once_with(as_of=self.doc["asOf"], statements=self.doc["companies"])
        self.assertEqual(rows, self.doc["companies"])
        self.assertEqual(set(result), {"status","asOf","generated","sha256","counts"})
        self.assertEqual(result["sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["asOf"], self.doc["asOf"])
        self.assertNotIn(rows[0]["issuerLei"], str(result))
        self.assertTrue(all(type(v) is int and v >= 0 for v in result["counts"].values()))
        if result["generated"] == "2026-12-27T09:18:53Z":
            self.assertEqual([result["counts"][k] for k in ("issuer_periods","filing_receipts",
                "listing_references","reported_facts","withheld_rows","revised_periods",
                "adjacent_period_pairs","reviewed_pairs")], [190,218,196,1676,18,27,0,0])

    def test_invalid_or_future_filing_snapshot(self):
        for delta in (dict(schemaVersion=True),dict(dataset="other"),dict(source="untrusted"),
                      dict(generated="2999-01-01T00:00:00Z"),dict(asOf="9999-12-31"),
                      dict(companies=[]),dict(coverage=dict(self.doc["coverage"],listings=-1))):
            with self.assertRaises(ValueError):
                archive.annual_history_evidence(archive.payload(dict(self.doc,**delta)),self.today)

    def test_invalid_analyzer_results_do_not_replace_the_filing_review(self):
        for action in (dict(side_effect=RuntimeError("PRIVATE")),dict(return_value={"PRIVATE":1}),
                       dict(return_value=dict.fromkeys(archive._ANNUAL_COUNTS,False))):
            with patch("financial_history.esef_history_coverage",**action):
                rows, source = archive.annual_history_evidence(self.raw,self.today)
            self.assertEqual(rows, self.doc["companies"])
            self.assertEqual(source, {"status":"unavailable"})

    def test_commercial_replay_and_identity(self):
        source, leads = self.commercial()
        self.assertEqual((source,leads), self.commercial())
        self.assertEqual(set(leads), {c["id"] for c in self.directory["companies"]})
        self.assertEqual(source["archiveRows"], self.index["total"])
        self.assertEqual(source["partitionCount"], len(self.index["months"]))
        self.assertEqual(source["reviewLeads"], sum(map(len,leads.values())))
        if self.index["generated"] == "2026-12-28T15:07:01+00:00" and self.directory["generation"] == 52:
            self.assertEqual((source["archiveRows"],source["reviewLeads"],source["issuersWithLeads"]),
                             (7300,21,12))
            cadeler, = [x for x in leads["CDLR.OL"] if x["sourceUrl"].endswith("/689784")]
            self.assertEqual(cadeler["topics"], ["customer","contract"])
            self.assertFalse(cadeler["relationshipVerified"])
            self.assertTrue(cadeler["reviewRequired"])
            self.assertNotIn("counterparty", cadeler)

    def test_invalid_index_and_partitions(self):
        read = pathlib.Path.read_bytes
        folder = self.data / "news-store"
        def check(target, changes):
            original = json.loads(read(target))
            for change in changes:
                def altered(path):
                    return archive.payload(dict(original, **change)) if path == target else read(path)
                with patch.object(pathlib.Path,"read_bytes",altered), self.assertRaises(ValueError):
                    self.commercial()
        months = self.index["months"]
        check(folder/"index.json", [dict(total=0),dict(total=self.index["total"]+1),
              dict(months=months*2),dict(generated="2999-01-01T00:00:00Z"),
              dict(months=[dict(month="../bad",count=1)]),
              dict(months=[dict(months[0],first="2000-01-01T00:00:00Z"),*months[1:]])])
        target = folder/(months[-1]["month"]+".json")
        check(target, [dict(month="bad"),dict(items=[])])
        rows = json.loads(read(target))["items"]
        later = archive._evidence_time(self.index["generated"]) + dt.timedelta(microseconds=1)
        changes = [dict(id=""),dict(url="http://example.invalid"),dict(available=later.isoformat())]
        if len(rows) > 1:
            changes.append(dict(id=rows[1]["id"]))
        with patch("relationship_discovery.commercial_review") as analyze:
            check(target, [dict(items=[dict(rows[0], **change), *rows[1:]]) for change in changes])
            analyze.assert_not_called()

    def test_private_projection_and_verified_zero(self):
        empty = {c["id"]:[] for c in self.directory["companies"]}
        with patch("relationship_discovery.commercial_review",return_value=empty):
            source, leads = self.commercial()
            self.assertEqual((source["status"],source["reviewLeads"],leads),("ok",0,empty))
        key = "TEST.OL"
        pointer = dict(routeId=key, sourceIssuer="TEST", sourceUrl="https://newsweb.oslobors.no/message/123",
                       topics=["customer"], published=STAMP, available=None,
                       reviewRequired=True, relationshipVerified=False)
        def projected(result):
            with patch("relationship_discovery.commercial_review",return_value=result), \
                    patch.object(archive,"_indexed_notices",return_value=(archive._evidence_time(STAMP),[],{})):
                return archive.commercial_snapshot({"companies":[{"id":key}]}, [], self.data, self.today)
        self.assertEqual(projected({key:[pointer]})[0]["reviewLeads"],1)
        for delta in (dict(relationshipVerified=True),dict(reviewRequired=False),dict(available="2999-01-01T00:00:00Z"),
                      dict(headline="PRIVATE"),dict(amount=10),dict(routeId="OTHER"),dict(topics=["private"])):
            with self.assertRaises(ValueError):
                projected({key:[dict(pointer, **delta)]})
        with self.assertRaises(ValueError):
            projected({})

    def test_independent_failures_never_report_zero(self):
        def offline(url):
            raise TimeoutError("PRIVATE")
        for failed, other, name in (("annualHistory","commercial","financial_history.esef_history_coverage"),
                                    ("commercial","annualHistory","relationship_discovery.commercial_review")):
            with patch(name, side_effect=RuntimeError("PRIVATE")), patch.object(archive,"store_discovery") as save:
                status = archive.discover_private(None, archive.ROOT, dt.date.fromisoformat(self.today), offline)
            obj = save.call_args.args[1]
            self.assertEqual(status, "partial")
            self.assertEqual(obj["sources"][failed], {"status":"unavailable"})
            self.assertEqual(obj["sources"][other]["status"], "ok")
            self.assertFalse(obj["publicPublication"])
            self.assertNotIn("PRIVATE", str(obj))
            for issuer in obj["issuers"].values():
                self.assertEqual("commercialReview" in issuer, failed != "commercial")
                self.assertIn("positions",issuer)
                self.assertIn("filingReview",issuer)


class RegisterSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.directory = dict(generation=7, payloadHash="f"*64, companies=[{"id":"A.OL"}])
        common = dict(public=True, checkedOn="2026-12-28", validUntil="2027-01-10")
        self.a, self.b = ("1".zfill(18) + "95", "2".zfill(18) + "92")
        self.link = dict(common, record="rr-1", child=self.b, parent=self.a, status="PUBLISHED",
                         active=True, kind="IS_DIRECTLY_CONSOLIDATED_BY")
        self.case = dict(common, record="case-1", subject=self.a, eventOn="2020-01-02",
                         role="subject", reviewed=True)
        self.register = dict(entities=[dict(common, lei=k, active=True, status="ISSUED")
                                       for k in (self.a, self.b)],
                             matches=[dict(common, issuer="A.OL", lei=self.a, reviewed=True)],
                             relationships=[self.link, self.link,
                                            dict(self.link, record="rr-2", kind="IS_ULTIMATELY_CONSOLIDATED_BY")])
        def batch(source, rows):
            return dict(common, generation=7, payloadHash="f"*64, source=source, revision=2,
                        counts={k:len(v) for k,v in rows.items()}, rows=rows)
        self.batches = dict(register=batch("GLEIF", self.register),
                            events=batch("Sentinel", {"events":[self.case,self.case]}))

    def pins(self):
        return {k:archive.hashlib.sha256(archive.payload(v)).hexdigest() for k,v in self.batches.items()}

    def run_batch(self, pins=None):
        return archive.register_snapshot(self.directory, self.batches,
                                         self.pins() if pins is None else pins, "2026-12-29")

    def test_repeatable_private_queues(self):
        with patch.object(archive, "store_discovery") as save, patch.object(archive,"discovery_fetch") as get:
            result = self.run_batch()
            self.assertEqual(archive.payload(result), archive.payload(self.run_batch()))
            save.assert_not_called()
            get.assert_not_called()
        self.assertEqual(result["status"], "inputs_checked")
        self.assertIs(result["publicPublication"], False)
        self.assertIs(result["reviewRequired"], True)
        pair, = result["accounting"]
        self.assertEqual((pair["childIssuer"],pair["parentIssuer"],len(pair["references"])),(None,"A.OL",2))
        event, = result["events"]
        self.assertEqual((event["issuer"], event["eventOn"]), ("A.OL","2020-01-02"))
        self.assertEqual(result["sources"]["register"]["sha256"], self.pins()["register"])
        self.assertNotRegex(str(result), "beneficial|ownership|percentage|headline|rawBody")

    def test_absence_is_not_zero(self):
        for name, field in [("events","events"),("register","relationships")]:
            batch = self.batches[name]
            batch["rows"][field] = []
            batch["counts"][field] = 0
        result = self.run_batch()
        self.assertEqual((result["status"], result["accounting"], result["events"]), ("inputs_checked",[],[]))
        del self.batches["events"]
        result = self.run_batch()
        self.assertEqual(result["status"], "partial")
        self.assertNotIn("events",result)
        self.assertEqual(result["sources"]["events"], {"status":"unavailable"})
        del self.batches["register"]
        self.assertNotIn("accounting",self.run_batch())

    def test_unusable_bindings_cannot_claim_empty_coverage(self):
        for batch, field in [("register","relationships"),("events","events")]:
            self.batches[batch]["rows"][field] = []
            self.batches[batch]["counts"][field] = 0
        self.register["entities"][0]["status"] = "LAPSED"
        self.assertNotIn("accounting", self.run_batch())
        self.register["entities"][0]["status"] = "ISSUED"
        self.register["matches"].append(dict(self.register["matches"][0], lei=self.b))
        self.batches["register"]["counts"]["matches"] = 2
        self.assertNotIn("events", self.run_batch())
        self.register["matches"].pop()
        self.batches["register"]["counts"]["matches"] = 1
        self.register["entities"][0]["registry"] = "RA000472:001 234 567"
        self.register["matches"][0]["registry"] = "RA000472:001234567"
        self.assertEqual(self.run_batch()["status"], "inputs_checked")
        self.register["entities"][1]["registry"] = "RA000472:001234567"
        self.assertEqual(self.run_batch()["status"], "partial")

    def test_pins_bind_revision_and_content(self):
        pins = self.pins()
        self.batches["events"]["revision"] += 1
        self.assertNotIn("events", self.run_batch(pins))
        self.register["relationships"][0]["record"] = "rr-3"
        self.assertNotIn("accounting", self.run_batch(pins))
        self.assertNotIn("events", self.run_batch({}))

    def test_wrong_manifest_and_stale_evidence(self):
        original = self.batches["events"]
        for change in [dict(public=1), dict(private=True), dict(generation=8), dict(source="GLEIF"),
                       dict(revision=True), dict(payloadHash="0"*64), dict(validUntil="2026-12-29"),
                       dict(checkedOn="2026-12-30"), dict(checkedOn="2026-01-01"),
                       dict(counts={"events":1}), dict(counts={"events":True})]:
            with self.subTest(change=change):
                self.batches["events"] = dict(original, **change)
                result = self.run_batch()
                self.assertNotIn("events",result)
                self.assertEqual(result["sources"]["register"]["pairs"],1)
        self.batches["events"] = original
        self.case["validUntil"] = "2026-12-29"
        self.assertNotIn("events", self.run_batch())

    def test_restricted_subject_and_conflict(self):
        self.case.update(public=False, rawBody="PRIVATE")
        result = self.run_batch()
        self.assertNotIn("PRIVATE", str(result))
        self.assertNotIn("events", result)
        del self.case["rawBody"]
        self.case.update(public=True, subject=self.b)
        result = self.run_batch()
        self.assertEqual((result["events"],result["status"]),([], "partial"))
        self.batches["events"]["rows"]["events"][0] = dict(self.case,subject=self.a)
        self.assertEqual(self.run_batch()["events"],[])
        self.register["matches"][0]["issuer"] = "OUTSIDE"
        self.assertNotIn("accounting", self.run_batch())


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

    def test_pair_review_private_replay(self):
        import hashlib
        directory = {"companies":[dict(id=k, kind="listed", listingIds=[k]) for k in ("A","B","C")]}
        graph = dict(schemaVersion=1,compiledOn="2026-12-15",relationships=[],entities=[
            dict(id=k.lower(),name=k,aliases=[k],listingId=k) for k in ("A","B","C")])
        stamp = "2026-12-16T12:00:00Z"
        def lead(i, pair):
            url = "https://example.org/doc/" + str(i)
            identity = "|".join((url,"co_mention",*pair,"None"))
            return dict(id=hashlib.sha256(identity.encode()).hexdigest(),newsId=str(i),entityIds=pair,
                        issuerTicker=None,candidateType="co_mention",published=stamp,sourceUrl=url,
                        status="review_required",relationshipVerified=False,amount=None)
        a,b,c=lead(1,["a","b"]),lead(2,["a","b"]),lead(3,["a","c"])
        review = dict(schemaVersion=1,generated=stamp,candidates=[c,b,a,a])
        with tempfile.TemporaryDirectory() as temp:
            data=pathlib.Path(temp)
            def run(day="2026-12-17"):
                return archive.pair_snapshot(directory,data,day)
            with self.assertRaises(FileNotFoundError):
                run()
            def write():
                for name,value in (("company-relationships",graph),("relationship-review",review)):
                    (data/(name+".json")).write_text(json.dumps(value),encoding="utf8")
            write()
            counts,pairs=run()
            self.assertEqual([x["sourceCount"] for x in pairs["unresolvedPairs"]],[2,1])
            self.assertEqual(pairs["unresolvedPairs"][0]["issuerIds"],["A","B"])
            self.assertFalse(pairs["existingPairs"])
            self.assertNotIn("https:",str(pairs))
            review["candidates"].reverse()
            write()
            self.assertEqual((counts,pairs),run())
            for day in ("2026-12-15","2026-12-18"):
                with self.assertRaises(ValueError):
                    run(day)
            review["candidates"].append(dict(a,revoked=True))
            write()
            self.assertEqual(run()[1]["unresolvedPairs"][0]["sourceCount"],1)
            directory["companies"][1]["listingIds"] = ["ref:XOSL:B"]
            graph["entities"][1]["listingId"] = "grid:XOSL:B"
            write()
            self.assertEqual(run()[0]["unmatchedPairs"],1)
            directory["companies"][1]["listingIds"] = ["B"]
            graph["entities"][1]["listingId"] = "B"
            graph["entities"].append(dict(graph["entities"][1],id="alias",held=True))
            write()
            self.assertEqual(run()[0]["unmatchedPairs"],1)
            graph["entities"].pop()
            write()
            for flag in (dict(denied=True),dict(rights="revoked"),dict(eligible=False)):
                directory["companies"][1] = dict(id="B",kind="listed",listingIds=["B"],**flag)
                self.assertEqual(run()[0]["unmatchedPairs"],1)
            directory["companies"][1] = dict(id="B",kind="listed",listingIds=["B"])
            directory["companies"].append(dict(id="D",kind="listed",listingIds=["B"]))
            self.assertEqual(run()[0]["unmatchedPairs"],1)
            graph["entities"][0]["blocked"]=True
            write()
            self.assertFalse(run()[1]["unresolvedPairs"])

    def test_complete_replay_and_partial_reporting(self):
        import listing_identity_r2
        directory, _, _ = listing_identity_r2.private_inputs(archive.ROOT)
        def generated(path):
            stamp = json.loads((archive.ROOT/"data"/path).read_bytes())["generated"]
            return archive._evidence_time(stamp).date()
        today = max(generated("fundamentals-esef-v1.json"), generated("news-store/index.json"))
        period = today.replace(month=((today.month-1)//3)*3+1, day=1) - dt.timedelta(days=1)
        source = (f'<a href="/FondInnehavLista/download?filnamn=Fondinnehav_{period.year}'
                  f'Q{period.month//3}_{today} 13.39.zip">').encode()
        def fetch(url):
            return source if url==archive.FI_PAGE else b'{"private":"not for retention"}'
        def review(root,directory,history,*args,**kwargs):
            from company_history import research_backlog
            return research_backlog(directory,history)
        with patch("private_observation_archive.store_discovery") as save, \
                patch("relationship_discovery.swedish_funds",return_value=[dict(isin="none",period=period.isoformat())]), \
                patch("esef_filing_index.private_review",side_effect=review):
            self.assertEqual(archive.discover_private(None,archive.ROOT,today,fetch), "verified")
            obj=save.call_args.args[1]
            self.assertEqual(obj["generation"],directory["generation"])
            self.assertEqual(obj["sources"]["funds"]["period"],period.isoformat())
            self.assertNotIn("not for retention",str(obj))
            self.assertTrue(all(x["reviewRequired"] for x in obj["issuers"].values()))
            self.assertEqual(obj["sources"]["annualHistory"]["status"], "ok")
            self.assertEqual(obj["sources"]["commercial"]["status"], "ok")
            self.assertEqual(obj["sources"]["pairs"]["status"], "ok")
            self.assertEqual(set(obj["pairReview"]), {"existingPairs", "unresolvedPairs"})
            for group, rows in obj["pairReview"].items():
                self.assertEqual(len(rows), obj["sources"]["pairs"][group])
                self.assertTrue(all(r["reviewRequired"] and not r["relationshipVerified"] for r in rows))
            self.assertTrue(all(isinstance(x["commercialReview"],list) for x in obj["issuers"].values()))
            self.assertFalse(obj["publicPublication"])
            self.assertEqual(set(obj["issuers"]), {c["id"] for c in directory["companies"]})
            self.assertEqual(archive.discover_private(None,archive.ROOT,today,fetch), "verified")
            self.assertEqual(archive.payload(obj),archive.payload(save.call_args.args[1]))
            self.assertEqual(archive.discover_private(None,archive.ROOT,dt.date(2026,12,22),fetch), "partial")
            earlier=save.call_args.args[1]["sources"]
            self.assertNotIn("pairReview",save.call_args.args[1])
            for key in ("annualHistory","commercial","pairs"):
                self.assertEqual(earlier[key], {"status":"unavailable"})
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

class AnnualGapAdapter(unittest.TestCase):
    def review(self, reader, limit=5):
        candidates = [dict(jsonUrl=f"https://filings.xbrl.org/{i}.json") for i in range(8)]
        with patch("esef_filing_index.annual_gap_plan", return_value=dict(candidates=candidates)):
            return archive.private_annual_gap_review(None, "2026-06-30", b"index", reader, limit=limit)

    def test_five_attempts_including_malformed_reports(self):
        calls = []
        def invalid(url):
            calls.append(url)
            return url, b"{}"
        out = self.review(invalid)
        self.assertEqual((len(calls), out["attempted"], out["held"], out["deferred"]), (5,5,5,3))
        self.assertFalse(out["records"] or out["stopped"])
        for limit in (True, -1, 6, 2.0):
            with self.assertRaises(ValueError):
                self.review(invalid, limit)
        self.assertEqual(self.review(invalid, 0)["deferred"], 8)
        self.assertEqual(len(calls), 5)

    def test_stop_on_transport_or_source_mismatch_without_retry(self):
        def unavailable(url):
            raise OSError("private error")
        for reader in (unavailable, lambda url:("https://elsewhere.invalid", b"{}")):
            out = self.review(reader)
            self.assertTrue(out["stopped"])
            self.assertEqual((out["attempted"],out["deferred"]), (1,7))
            self.assertFalse(out["records"])
            self.assertNotIn("private error", str(out))


if __name__=="__main__":
    unittest.main()
