import json,sqlite3,sys,tempfile,unittest,shutil
from pathlib import Path
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from financial_history import build,filing,identity,audit_history,snapshot_coverage

class HistoryAuditTests(unittest.TestCase):
    def setUp(self):
        self.cutoff = "2026-06-30"
        self.security = dict(listingId="A", isin="NO0010096985", mic="XOSL", currency="NOK")
        self.price = dict(self.security, date="2026-06-10", close=50, adjusted=False,
                          sourceUrl="https://example.org/a", sessionComplete=True, available="2026-06-10")
        self.lei = "A" * 18 + "12"
        self.identity = dict(self.security, issuerLei=self.lei, reviewed=True, validFrom="2025-01-01",
                             available="2025-01-05", evidence="https://example.org/issuer")
        self.receipt = dict(published="2026-03-01", available="2026-03-02", url="https://example.org/report")
        self.statement = dict(issuerLei=self.lei, periodStart="2025-01-01", periodEnd="2025-12-31",
                              currency="EUR", listingIds=["A"], metrics={"revenue": "500"},
                              filings=[self.receipt], identityMatch="reviewed", consolidationVerified=True)
        self.split = dict(self.security, type="split", effectiveDate="2026-06-10", factor=2,
                          available="2026-06-10", status="completed", corporateActionSource="https://example.org/action")

    def audit(self, **args):
        defaults = dict(as_of=self.cutoff, closes=[self.price], identities=[self.identity],
                        statements=[self.statement])
        return audit_history(**{**defaults, **args})

    def test_basis_and_duplicate_sessions(self):
        unknown = self.price.copy()
        del unknown["adjusted"]
        report = self.audit(closes=[self.price, self.price.copy(), dict(self.price, adjusted=True), unknown])
        self.assertEqual([report[k+"_closes"] for k in ("raw","adjusted","unknown","duplicate")], [1,1,1,1])
        self.assertEqual(report["matched_closes"], 2)
        self.assertEqual(report["unmatched_closes"], 1)
        self.assertTrue(all(type(v) is int for v in report.values()))

    def test_conflicts_never_depend_on_row_order(self):
        rows = [self.price, dict(self.price, close=51), dict(self.price, adjusted=True)]
        report = self.audit(closes=rows)
        self.assertEqual(report, self.audit(closes=reversed(rows)))
        self.assertEqual(report["conflicting_closes"], 1)
        self.assertEqual(report["matched_closes"], 1)
        self.assertEqual(self.audit(closes=[self.price,dict(self.price,mic="XSTO")])["matched_closes"], 0)

    def test_exact_dated_identity(self):
        for patch in (dict(listingId="B"), dict(isin="NO0010096986"), dict(mic="XSTO"),
                      dict(currency="SEK"), dict(validFrom="2026-06-11"), dict(validTo="2026-06-09"),
                      dict(issuerLei="B"*18+"34"), dict(available="2026-07-01"), dict(reviewed=False)):
            self.assertEqual(self.audit(identities=[dict(self.identity, **patch)])["matched_closes"], 0)
        self.assertEqual(self.audit(identities=[self.identity,dict(self.identity, mic="XLON")])["matched_closes"],0)

    def test_invalid_prices_and_dates(self):
        with self.assertRaises(ValueError):
            self.audit(as_of="2026-02-29")
        for patch in (dict(close=True), dict(close=float("nan")), dict(close=0), dict(adjusted=1),
                      dict(date="2026-02-31"), dict(date="2026-07-01"), dict(sessionComplete=False),
                      dict(available="2026-07-01"), dict(sourceUrl="https://[bad")):
            self.assertEqual(self.audit(closes=[dict(self.price, **patch)])["invalid_closes"], 1)

    def test_split_is_a_boundary_never_an_inferred_adjustment(self):
        prices = [dict(self.price,date="2026-06-09",close=100), self.price]
        report = self.audit(closes=prices,actions=[self.split,self.split])
        self.assertEqual((report["completed_splits"],report["raw_closes"],report["adjusted_closes"]), (1,2,0))
        self.assertEqual(prices[0]["close"],100)
        conflict = self.audit(actions=[self.split,dict(self.split,factor=3)])
        self.assertEqual((conflict["completed_splits"],conflict["matched_closes"]), (0,0))
        self.assertEqual(self.audit(as_of="2026-06-09",actions=[self.split])["completed_splits"],0)

    def test_uncertain_transitions(self):
        transition = dict(self.split,type="transition",previousTicker="OLD",previousIsin="NO0010096986",
                          historyPolicy="separate_predecessor_security")
        self.assertEqual(self.audit(actions=[transition])["action_boundaries"],1)
        for patch in (dict(status="provisional"), dict(previousIsin=None), dict(effectiveDate=None),
                      dict(corporateActionSource=None),dict(historyPolicy="merge")):
            report = self.audit(actions=[dict(transition, **patch)])
            self.assertEqual((report["uncertain_actions"],report["matched_closes"]), (1,0))

    def test_transition_gates_each_side_and_ignores_future_evidence(self):
        old = "NO0010096986"
        transition = dict(self.split,type="transition",previousTicker="OLD",previousIsin=old,
                          historyPolicy="separate_predecessor_security")
        earlier = dict(self.price,date="2026-06-09")
        for quote, expected in ((earlier,0), (self.price,1), (dict(earlier,isin=old),1),
                                (dict(self.price,isin=old),0)):
            report = self.audit(closes=[quote],actions=[transition],
                                identities=[dict(self.identity,isin=quote["isin"])])
            self.assertEqual(report["matched_closes"],expected)
        moved = dict(earlier, mic="XSTO", currency="SEK")
        moved_id = dict(self.identity, mic="XSTO", currency="SEK")
        self.assertEqual(self.audit(closes=[moved], identities=[moved_id],
                                    actions=[transition])["matched_closes"], 0)
        self.assertEqual(self.audit(actions=[dict(transition,previousIsin="x")])["action_boundaries"],0)
        self.assertEqual(self.audit(actions=[dict(self.split,available="2026-07-01")]),self.audit())
        self.assertEqual(self.audit(actions=[self.split,dict(self.split,mic="XSTO")])["completed_splits"],0)

    def test_incomplete_or_unverified_rows_cannot_match(self):
        for key in ("available", "sessionComplete"):
            price = self.price.copy()
            del price[key]
            self.assertEqual(self.audit(closes=[price])["matched_closes"],0)
        self.assertEqual(self.audit(statements=[dict(self.statement,consolidationVerified=False)])["matched_closes"],0)
        for value in (None, "NaN", True, "unknown"):
            self.assertEqual(self.audit(statements=[dict(self.statement,metrics={"revenue":value})])["issuer_periods"],0)
        other = dict(self.statement,issuerLei="B"*18+"34")
        ambiguous = [self.statement,other,dict(other,metrics={"revenue":"499"})]
        self.assertEqual(self.audit(statements=ambiguous)["matched_closes"],0)

    def test_multiple_classes_are_one_issuer_period(self):
        b = dict(self.statement,listingIds=["B","A","B"])
        report = self.audit(statements=[self.statement,b])
        self.assertEqual((report["issuer_periods"],report["listing_references"]), (1,2))
        other = dict(self.statement,issuerLei="C"*18+"34")
        self.assertEqual(self.audit(statements=[self.statement,other])["matched_closes"],0)
        pending = dict(self.statement,identityMatch="unreviewed",consolidationVerified=False)
        report = self.audit(statements=[pending])
        self.assertEqual((report["unreviewed_periods"],report["unverified_consolidation"],report["matched_closes"]), (1,1,0))

    def test_revisions_require_publication_and_availability(self):
        late = dict(self.receipt, published="2026-06-29",available="2026-07-01")
        revision = dict(self.statement,filings=[late],metrics={"revenue":"499"})
        rows = [self.statement,revision]
        before = self.audit(statements=rows)
        self.assertEqual((before["issuer_periods"],before["withheld_statements"],before["revised_periods"]), (1,1,0))
        self.assertEqual(self.audit(statements=rows,as_of="2026-07-01")["revised_periods"],1)
        for filings in ([self.receipt,late], [dict(self.receipt,published=None)], [dict(self.receipt,available=None)]):
            self.assertEqual(self.audit(statements=[dict(self.statement,filings=filings)])["issuer_periods"],0)
        conflict = rows + [dict(revision,metrics={"revenue":"501"})]
        report = self.audit(statements=conflict,as_of="2026-07-01")
        self.assertEqual((report["conflicting_periods"],report["issuer_periods"]), (1,0))
        self.assertEqual(report,self.audit(statements=reversed(conflict),as_of="2026-07-01"))


    def snapshot(self, **args):
        defaults = dict(as_of=self.cutoff,
            snapshots=[dict(source="Cboe Europe", rows=[self.price])],
            coverage=[dict(id="A", figi="F", mic="XOSL", isin=self.security["isin"])],
            registry=[dict(self.security, registryMic="XOSL", figi="F", lei=self.lei,
                           status="verified", checkedAt="2026-03-10")],
            statements=[self.statement])
        return snapshot_coverage(**dict(defaults, **args))

    def test_snapshot_observations_and_execution_venue(self):
        previous = dict(date="2026-06-08", close=44)
        row = dict(self.price, previous=previous, volume=0)
        del row["adjusted"]
        snap = dict(source="Cboe Europe", session="2026-06-12", retained=[row])
        result = self.snapshot(snapshots=[snap, snap])
        self.assertEqual(result["listing_days"], 2)
        for key in ("parent_days", "previous_days", "unknown_basis", "retained", "zero_volume",
                    "cboe_alternate_book", "candidate_listings"):
            self.assertEqual(result[key], 1, key)
        for bad in [dict(previous, date=row["date"]), dict(previous, close=False), dict(previous, mic="XLON")]:
            result = self.snapshot(snapshots=[dict(snap, retained=[dict(row, previous=bad)])])
            self.assertEqual(result["listing_days"], 1)
            self.assertEqual(result["invalid_previous"], 1)

    def test_snapshot_conflicting_price_identity_and_basis(self):
        for patch in [dict(close=49), dict(currency="EUR"), dict(adjusted=True), dict(mic="XSTO"),
                      dict(inventoryIsin="SE0000000000"), dict(executionMic="CEUX")]:
            rows = [self.price, dict(self.price, **patch)]
            result = self.snapshot(snapshots=[dict(source="Cboe Europe", rows=rows)])
            self.assertEqual(result["conflicting_days"], 1, patch)
            self.assertEqual(result["candidate_listings"], 0)
        for field in ("currency", "mic", "isin"):
            row = dict(self.price, **{field: {"currency":"EUR", "mic":"XLON", "isin":"SE0000000000"}[field]})
            self.assertEqual(self.snapshot(snapshots=[dict(source="venue", rows=[row])])["identity_matches"], 0)

    def test_snapshot_identity_and_filing_cutoffs(self):
        self.assertEqual(self.snapshot()["candidate_listings"], 1)
        reg = dict(self.security, registryMic="XOSL", figi="F", lei=self.lei,
                   status="verified", checkedAt=self.price["date"])
        for rows in ([reg], [reg, reg], [dict(reg, checkedAt="2026-07-01")]):
            self.assertEqual(self.snapshot(registry=rows)["prior_identities"], 0)
        for changes in (dict(available=self.price["date"]), dict(available=None), dict(available="2026-07-01")):
            late = dict(self.statement, filings=[dict(self.receipt, **changes)])
            self.assertEqual(self.snapshot(statements=[late])["candidate_listings"], 0)
            self.assertEqual(self.snapshot(statements=[self.statement, late])["candidate_listings"], 1)
        for other in (dict(self.statement, issuerLei="B"*18+"34"), dict(self.statement, metrics={"revenue": 25})):
            self.assertEqual(self.snapshot(statements=[self.statement, other])["candidate_listings"], 0)

    def test_snapshot_late_corrections_and_disputed_parents(self):
        price = dict(self.price, previous=dict(date="2026-06-08", close=44))
        reg = dict(self.security, registryMic="XOSL", figi="F", lei=self.lei,
                   status="verified", checkedAt="2026-03-10")
        rows = [price, dict(price, close=60, available="2026-07-01")]
        result = self.snapshot(snapshots=[dict(source="venue", rows=rows)],
                               registry=[reg, dict(reg, checkedAt="2026-07-01")])
        self.assertEqual(result["candidate_listings"], 1)
        self.assertEqual(result["listing_days"], 2)
        price["previous"]["close"] = 1
        for patch in (dict(adjusted=0), dict(sessionComplete=1), dict(previous=dict(date="2026-06-08", close=True)),
                      dict(previous=dict(date="2026-06-09", close=45))):
            pair = [price, dict(price, **patch)]
            for order in (pair, pair[::-1]):
                r = self.snapshot(snapshots=[dict(source="venue", rows=order)])
                self.assertEqual((r["listing_days"], r["conflicting_days"]), (0, 1))

    def test_sec_publication_requires_exact_timestamp_and_issuer(self):
        f = dict(accession="0000080420-26-000143", url="https://www.sec.gov/Archives/test", published="2026-03-02")
        c = dict(issuerCik="0000080420", periodEnd="2025-12-31", filings=[f])
        x = dict(sourceAccession=f["accession"], sourceIssuer=c["issuerCik"], sourceFeed="sec_edgar",
                 match="issuer_code", regulatory=True, filingDate=f["published"], url=f["url"],
                 published="2026-03-02T10:00:00Z")
        self.assertEqual(self.snapshot(sec=[c], archive=[x])["sec_publication_matches"], 1)
        for patch in (dict(sourceIssuer="0000080421"), dict(url="https://example.org"),
                      dict(published="2026-03-02T25:00:00Z"), dict(filingDate="2026-07-01")):
            self.assertEqual(self.snapshot(sec=[c], archive=[dict(x, **patch)])["sec_publication_matches"], 0)

    def test_snapshot_real_files(self):
        data = ROOT / "data"
        load = lambda name: json.loads((data / (name+".json")).read_bytes())
        snapshots = [json.loads(p.read_bytes()) for p in sorted(data.glob("*-closes-v1.json"))]
        result = snapshot_coverage(as_of="9999-12-31", snapshots=snapshots,
            coverage=load("listing-coverage-v1")["records"], registry=load("registry-isin-v1")["records"],
            statements=load("fundamentals-esef-v1")["companies"], sec=load("fundamentals-sec-v1")["companies"],
            archive=load("sec-filings")["items"])
        self.assertTrue(all(type(v) is int and v >= 0 for v in result.values()))
        self.assertGreater(result["candidate_issuers"], 0)
        self.assertLessEqual(result["candidate_issuers"], result["candidate_listings"])
        self.assertLessEqual(result["candidate_listings"], result["prior_identities"])
        self.assertEqual(result["listing_days"], result["parent_days"]+result["previous_days"])
        self.assertGreater(result["retained"], 0)
        self.assertGreater(result["previous_days"], 0)

class V54(unittest.TestCase):
    def test_revision_and_no_merge(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/"repo";(root/"data").mkdir(parents=True);(root/"database").mkdir()
            for p in ("0002_research_assets.sql","0003_financial_history.sql"):shutil.copy(ROOT/"database"/p,root/"database"/p)
            def write(n,d):(root/"data"/n).write_text(json.dumps(d))
            f={"asOf":"2026-09-30","published":"2026-10-22","period":"Q3","currency":"NOK","sourceUrl":"https://example.com/filing","metrics":{"revenue":100,"operatingIncome":20}}
            write("fundamentals.json",{"companies":{"OLD":f}})
            write("issuer-identities.json",{"entities":[{"ticker":"NEW","name":"Example","isin":"NEW-ISIN","previousIsin":"OLD-ISIN","previousTicker":"OLD","historyPolicy":"separate_predecessor_security","corporateActionSource":"https://example.com/action"}]})
            path=Path(tmp)/"warehouse.sqlite"
            first=build(root,path,observed_at="2026-11-01T00:00:00Z")
            self.assertEqual(first["financial_revision"],1);self.assertEqual(first["corporate_action_evidence"],1)
            self.assertEqual(first,build(root,path,observed_at="2026-11-02T00:00:00Z"))
            f["metrics"]["revenue"]=101;write("fundamentals.json",{"companies":{"OLD":f}})
            revised=build(root,path,observed_at="2026-11-03T00:00:00Z");self.assertEqual(revised["financial_revision"],2)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM financial_revision WHERE previous_fingerprint IS NOT NULL").fetchone()[0],1)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM filing_fact WHERE issuer='NEW'").fetchone()[0],0)
            with self.assertRaises(ValueError):build(root,path,[{"subject":"X","filing":f}])
    def test_invalid_facts(self):
        self.assertIsNone(filing("X",{"asOf":"2026-02-30"}))
        self.assertNotIn("evidence",identity({"ticker":"X","name":"X","evidence":"javascript:bad"}))
    def test_repo_path_rejected(self):
        with self.assertRaises(ValueError):build(ROOT,ROOT/"private.sqlite")
