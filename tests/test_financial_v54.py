import json,sqlite3,sys,tempfile,unittest,shutil
from pathlib import Path
from contextlib import closing
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from financial_history import build,filing,identity,audit_history,snapshot_coverage,esef_history_coverage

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

class EsefHistoryTests(unittest.TestCase):
    def annual(self, year=2025, lei="00000000000000000195", **changes):
        end, stamp = f"{year}-12-31", f"{year+1}-03-01"
        receipt = dict(url=f"https://filings.xbrl.org/filing/{lei}-{end}-ESEF-SE-0",
                       published=stamp, available=stamp)
        row = dict(issuerLei=lei, periodStart=f"{year}-01-01", periodEnd=end, listingIds=["A"],
                   metrics={"assets": "500", "equity": "220", "netIncome": "-5", "revenue": "20"},
                   currency="SEK", filings=[receipt])
        return dict(row, **changes)

    def audit(self, *rows, cutoff="2026-06-30"):
        return esef_history_coverage(as_of=cutoff, statements=rows)

    def test_classes_and_copies(self):
        row = self.annual()
        other = dict(row, listingIds=["A", "B"], metrics=dict(row["metrics"], equity=220))
        r = self.audit(row, other, row)
        self.assertEqual((r["issuers"], r["issuer_periods"], r["listing_references"]), (1, 1, 2))
        self.assertEqual((r["reported_facts"], r["filing_receipts"], r["adjacent_period_pairs"]), (4, 1, 0))
        self.assertEqual(self.audit(row, self.annual(lei="00000000000000000292"))["issuer_periods"], 0)

    def test_adjacent_same_tag_only(self):
        first, last = self.annual(2024), self.annual()
        last["metrics"].pop("revenue")
        last["metrics"]["revenueFromContracts"] = "15"
        r = self.audit(last, first)
        self.assertEqual((r["adjacent_period_pairs"], r["shared_tags"], r["reviewed_pairs"]), (1, 3, 0))
        for row in (first,last):
            row.update(identityMatch="reviewed",consolidationVerified=True)
        self.assertEqual(self.audit(first,last)["reviewed_pairs"],1)
        self.assertEqual(self.audit(first, dict(last, currency="EUR"))["currency_changes"], 1)
        for change in ("2025-01-02", "2024-12-31"):
            self.assertEqual(self.audit(first, dict(last, periodStart=change))["adjacent_period_pairs"], 0)
        self.assertEqual(self.audit(self.annual(2023), last)["gaps"], 1)

    def test_bound_receipts(self):
        row = self.annual()
        f = row["filings"][0]
        for url in [f["url"].replace("2025", "2024"), f["url"]+"?x",
                    f["url"].replace(row["issuerLei"], "00000000000000000292"),
                    f["url"].replace("xbrl.org", "xbrl.org.example")]:
            self.assertEqual(self.audit(dict(row, filings=[dict(f, url=url)]))["issuer_periods"], 0)
        for patch in [dict(available=None), dict(published=None), dict(published="2026-03-05"),
                      dict(published="2025-12-30"), dict(available="2026-07-01")]:
            self.assertEqual(self.audit(dict(row,filings=[dict(f,**patch)]))["issuer_periods"],0)

    def test_amendment_never_backfills_or_creates_a_year(self):
        row = self.annual()
        f = row["filings"][0]
        late = dict(f, url=f["url"][:-1]+"1", published="2026-06-29", available="2026-07-01")
        newer = dict(row, filings=[f, late])
        before = self.audit(row, newer)
        self.assertEqual((before["reported_facts"], before["withheld_rows"]), (4, 1))
        after = self.audit(row, newer, cutoff="2026-07-01")
        self.assertEqual((after["reported_facts"], after["revised_periods"], after["filing_receipts"]), (4, 1, 2))
        conflict = dict(newer, metrics=dict(newer["metrics"], equity="7"))
        for order in ((row,conflict),(conflict,row)):
            r = self.audit(*order, cutoff="2026-07-01")
            self.assertEqual((r["issuer_periods"], r["conflicting_periods"]), (0, 1))

    def test_no_malformed_or_partial_facts(self):
        with self.assertRaises(ValueError):
            self.audit(cutoff="2026-02-29")
        row = self.annual()
        for patch in [dict(currency="eur"), dict(periodStart="2025-04-01"), dict(amended=True),
                      dict(unit="USD"),dict(scale=3),dict(metrics={"assets": 1}),
                      dict(metrics=dict(row["metrics"], invented=1))]:
            self.assertEqual(self.audit(dict(row, **patch))["issuer_periods"], 0)
        for flag in ("amended","restated","withdrawn"):
            filing = dict(row["filings"][0], **{flag:True})
            self.assertEqual(self.audit(dict(row,filings=[filing]))["issuer_periods"],0)
        for bad in [True, None, "NaN", "1_0", "Infinity", "1e20"]:
            broken = dict(row, metrics=dict(row["metrics"], assets=bad))
            self.assertEqual(self.audit(broken)["issuer_periods"], 0)

    def test_unusable_units_and_amendments(self):
        valid = self.annual()
        for change in (dict(scale=False),dict(segment="X"),dict(dimensions=["X"]),dict(amended=True)):
            bad = dict(valid, **change)
            r = self.audit(bad)
            self.assertEqual((r["withheld_rows"], r["conflicting_periods"]), (1, 0))
            self.assertEqual(self.audit(valid,bad)["conflicting_periods"],1)

    def test_public_snapshot_aggregate(self):
        doc = json.loads((ROOT / "data/fundamentals-esef-v1.json").read_bytes())
        r = esef_history_coverage(as_of=doc["asOf"], statements=doc["companies"])
        self.assertTrue(all(type(x) is int and x >= 0 for x in r.values()))
        self.assertGreater(r["issuer_periods"], 0)
        self.assertGreaterEqual(r["reported_facts"], 3 * r["issuer_periods"])
        self.assertLessEqual(r["adjacent_period_pairs"], r["issuer_periods"] - r["issuers"])
        if doc.get("generated")=="2026-12-27T09:18:53Z":
            self.assertEqual((r["issuer_periods"],r["withheld_rows"],r["reported_facts"],r["adjacent_period_pairs"]),
                             (190,18,1676,0))


class SecAnnualTests(unittest.TestCase):
    def setUp(self):
        self.cik = "0000000123"
        stamp = "2026-02-10T12:00:00Z"
        self.rows = {}
        self.doc = dict(cik=self.cik, taxonomy="us-gaap", lastSuccess=stamp, records=self.rows)
        self.meta = dict(listingIds=["A","B"], status="ok", lastSuccess=stamp,
                         records=4, path=f"data/sec-companyfacts/{self.cik}.json")
        self.index = dict(schemaVersion=1, lastAttempt=stamp, issuers={self.cik:self.meta},
                          sourceUrl="https://www.sec.gov/search-filings/edgar-application-programming-interfaces")
        self.add()

    def add(self, n=1, form="10-K", change=0, years=(2024,2025)):
        acc = f"0000000123-26-{n:06d}"
        url = f"https://www.sec.gov/Archives/edgar/data/123/{acc.replace('-', '')}/{acc}-index.htm"
        for y in years:
            end = f"{y}-12-31"
            for tag, start, v in [("NetIncomeLoss", f"{y}-01-01", -y+change), ("Assets", None, y*10)]:
                key = "|".join([tag, "USD", start or "", end, acc])
                self.rows[key] = dict(tag=tag, unit="USD", start=start, end=end, filed="2026-02-09",
                                      accession=acc, form=form, value=v, sourceUrl=url)
        self.meta["records"] = len(self.rows)

    def audit(self, cutoff="2026-02-10"):
        from financial_history import sec_annual_coverage
        out = sec_annual_coverage(as_of=cutoff, index=self.index, documents={self.cik:self.doc})
        self.assertTrue(all(type(v) is int and v >= 0 for v in out.values()))
        return out

    def test_comparatives_are_not_backdated_or_multiplied_by_listing(self):
        self.add(2)
        out = self.audit()
        self.assertEqual((out["issuers"],out["pairs"],out["facts"],out["earlier_observations"]), (1,1,4,0))
        self.assertEqual(self.audit("2026-02-09")["unavailable"],1)
        self.meta["listingIds"].append("A")
        self.assertEqual(self.audit()["pairs"],0)

    def test_no_mixed_accession_or_gap(self):
        self.rows.clear()
        self.add(years=(2024,))
        self.add(2,years=(2025,))
        self.assertEqual(self.audit()["pairs"],0)
        self.rows.clear()
        self.add(years=(2023,2025))
        self.assertEqual(self.audit()["pairs"],0)

    def test_conflict_and_amendment(self):
        self.add(2,change=1)
        self.assertEqual((self.audit()["pairs"],self.audit()["conflicts"]),(0,2))
        self.add(2,form="10-K/A")
        self.assertEqual((self.audit()["pairs"],self.audit()["revised"]),(0,2))

    def test_provenance_and_observation(self):
        row = next(iter(self.rows.values()))
        for k, v in dict(sourceUrl="https://www.sec.gov/other", filed="2026-02-11", value=True,
                         unit="EUR", form="10-Q", accession="bad", start="2024-03-01").items():
            old, row[k] = row[k], v
            self.assertEqual(self.audit()["pairs"],0,k)
            row[k] = old
        self.doc["lastSuccess"] = "2026-02-08T12:00:00Z"
        self.assertEqual(self.audit()["unavailable"],1)

    def test_contradictory_form_on_same_accession(self):
        key, row = next(iter(self.rows.items()))
        self.rows[key.replace("NetIncomeLoss","Revenues")] = dict(row,form="10-Q",tag="Revenues")
        self.meta["records"] += 1
        self.assertEqual(self.audit()["unavailable"],1)

    def test_retained_sec_inventory(self):
        from financial_history import sec_annual_coverage
        folder = ROOT/"data/sec-companyfacts"
        index = json.loads((folder/"index.json").read_bytes())
        docs = {p.stem:json.loads(p.read_bytes()) for p in folder.glob("[0-9]"*10+".json")}
        out = sec_annual_coverage(as_of=index["lastAttempt"][:10],index=index,documents=docs)
        self.assertEqual(out["issuers"]+out["unavailable"],len(index["issuers"]))
        self.assertLessEqual(out["pairs"],out["periods"])
        self.assertEqual(out["earlier_observations"],0)
        self.assertEqual(out["facts"],2*out["periods"])
        if index["lastAttempt"] == "2026-12-28T02:53:16Z":
            self.assertEqual([out[k] for k in ("issuers","facts","pairs","issuers_with_pairs",
                             "withheld","conflicts","revised","unavailable")],[56,580,231,53,36,17,1,0])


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


class DanishAvailabilityReviewTests(unittest.TestCase):
    def setUp(self):
        from financial_history import review_danish_availability
        self.check = review_danish_availability
        self.end = "2025-12-31"
        lei = "213800VGJC18MRKMZC33"
        key, figi = "registry:XCSE:BBG000BPKNV4", "BBG000BPKNV4"
        self.line = dict(id=key, figi=figi, isin="DK0062498333", mic="XCSE")
        self.ref = dict(listingId=key, registryMic="XCSE", figi=figi, isin=self.line["isin"],
                        currency="DKK", lei=lei, status="verified", checkedAt="2026-04-05")
        self.filing = dict(url=f"https://filings.xbrl.org/filing/{lei}-{self.end}-ESEF-DK-0",
                           published=None, available="2026-04-29")
        self.row = dict(listingIds=[key], issuerLei=lei, periodStart="2025-01-01", periodEnd=self.end,
                        currency="EUR", filings=[self.filing], consolidationVerified=False,
                        identityMatch="exact_isin_mic_figi_to_lei_unreviewed",
                        metrics=dict(assets="100", equity="40", liabilities="60", netIncome="0",
                                     operatingCashFlow="-3.25"))

    def review(self, *rows, **kw):
        args = dict(as_of="2026-06-01", statements=rows, coverage=[self.line], registry=[self.ref])
        return self.check(**dict(args, **kw))

    def test_no_publication_inference_or_chronology_change(self):
        d = self.review(self.row)
        self.assertFalse(d["publicationEligible"] or d["backtestEligible"])
        case, = d["cases"]
        self.assertEqual((case["published"], case["available"], case["currency"]), (None, "2026-04-29", "EUR"))
        self.assertFalse(case["identityReviewed"] or case["consolidationVerified"])
        self.assertEqual(case["derived"]["operatingCashLessNetIncome"], "-3.25")
        self.assertEqual(case["balance"], "ties")
        self.assertEqual(esef_history_coverage(as_of=d["asOf"], statements=[self.row])["issuers"], 0)
        self.assertIsNone(self.filing["published"])

    def test_conflicting_facts_or_identity_never_select_a_winner(self):
        for change in (dict(metrics=dict(self.row["metrics"], assets="101")), dict(currency="DKK"), dict(unit="USD"), dict(currency="XXX"),
                       dict(periodStart="2025-01-02"), dict(withdrawn=True), dict(dimensions=["region"]),
                       dict(filings=[dict(self.filing, available="2026-05-01")]),
                       dict(filings=[dict(self.filing, published="2026-04-28")]),
                       dict(issuerLei="5299008W2A69WX355710")):
            self.assertFalse(self.review(self.row, dict(self.row, **change))["cases"])
        for change in (dict(lei="5299008W2A69WX355710"), dict(registryMic="XOSL"), dict(revoked=True),
                       dict(isin="DK0062498334"), dict(figi="BBG000BP3TK2"), dict(checkedAt="2026-07-01")):
            self.assertFalse(self.review(self.row, registry=[dict(self.ref, **change)])["cases"])

    def test_receipt_guards_and_revision_order(self):
        for change in (dict(available="2026-02-29"), dict(available="2025-12-30"), dict(available="2027-01-01"),
                       dict(url=self.filing["url"]+"?x"), dict(url=self.filing["url"].replace("DK-", "NO-")),
                       dict(url=self.filing["url"].replace(self.end, "2025-01-01")), dict(revoked=True)):
            self.assertFalse(self.review(dict(self.row, filings=[dict(self.filing, **change)]))["cases"])
        self.assertFalse(self.review(dict(self.row, filings=[{k:v for k,v in self.filing.items() if k!="published"}]))["cases"])
        second = dict(self.filing, url=self.filing["url"][:-1]+"1", available="2026-05-16")
        revised = dict(self.row, filings=[second, self.filing])
        self.assertFalse(self.review(revised, as_of="2026-05-15")["cases"])
        case, = self.review(revised, revised)["cases"]
        self.assertEqual((case["available"], len(case["receipts"])), ("2026-05-16", 2))
        self.assertFalse(self.review(dict(self.row, filings=[second]))["cases"])

    def test_missing_liability_and_parent_income_not_plugged(self):
        facts = dict(assets="100", equity="40", parentNetIncome="2", operatingCashFlow="4")
        case, = self.review(dict(self.row, metrics=facts))["cases"]
        self.assertEqual(case["balance"], "missing_liabilities")
        self.assertNotIn("liabilities", case["reported"])
        self.assertNotIn("netIncome", case["reported"])
        self.assertIsNone(case["derived"]["operatingCashLessNetIncome"])
        case, = self.review(dict(self.row, metrics=dict(facts, liabilities="61.01")))["cases"]
        self.assertEqual((case["balance"], case["derived"]["balanceResidual"]), ("residual", "-1.01"))
        for value in (False, "NaN", "1e999", "1e-9999999", None, "10,000"):
            self.assertFalse(self.review(dict(self.row, metrics=dict(facts, assets=value)))["cases"])

    def test_retained_danish_cohort_is_disjoint(self):
        def load(name):
            return json.loads((ROOT / "data" / (name+".json")).read_bytes())
        doc = load("fundamentals-esef-v1")
        result = self.review(*doc["companies"], coverage=load("listing-coverage-v1")["records"],
                             registry=load("registry-isin-v1")["records"], as_of=doc["asOf"])
        self.assertEqual(result["counts"]["issuers"], len({r["issuerLei"] for r in result["cases"]}))
        self.assertEqual(result["counts"]["receipts"], sum(len(r["receipts"]) for r in result["cases"]))
        for case in result["cases"]:
            self.assertIsNone(case["published"])
            self.assertLessEqual(case["available"], doc["asOf"])
            self.assertTrue(all(r["published"] is None for r in case["receipts"]))
            self.assertTrue(all(k.startswith("registry:XCSE:") for k in case["listingIds"]))
        self.assertEqual(len({(r["issuerLei"],r["periodEnd"]) for r in result["cases"]}), len(result["cases"]))


class EuropeanStatementReviewTests(unittest.TestCase):
    def setUp(self):
        from financial_history import review_european_statements
        self.check = review_european_statements
        self.lei = "7245001I22ND6ZFHX623"
        self.link = dict(url=f"https://filings.xbrl.org/filing/{self.lei}-2025-12-31-ESEF-NL-0",
                         published="2026-03-13", available="2026-03-14")
        self.facts = dict(assets="12.25", liabilities="14.25", equity="-2", operatingCashFlow="-11",
                          netIncome="-2.50", parentNetIncome="10", revenue="50", operatingIncome="-6")
        self.row = dict(issuerLei=self.lei, listingIds=["ref:XAMS:ASM"], periodStart="2025-01-01",
                        periodEnd="2025-12-31", currency="EUR", filings=[self.link], metrics=self.facts,
                        identityMatch="exact_isin_mic_figi_to_lei_unreviewed", consolidationVerified=False)

    def review(self, *rows):
        return self.check(as_of="2026-06-01", statements=rows, registry=[],
                          coverage=[dict(id="ref:XAMS:ASM", mic="XAMS")])

    def test_reported_and_derived_values_are_distinct(self):
        report = self.review(self.row, self.row)
        self.assertEqual(report["counts"]["receipts"], 1)
        case, = report["cases"]
        self.assertEqual(case["reported"], self.facts)
        self.assertEqual(case["derived"], dict(operatingMarginPct="-12.00", balanceResidual="0.00",
                                               operatingCashLessNetIncome="-8.50"))
        self.assertFalse(case["holds"])
        self.assertFalse(case["identityReviewed"] or case["consolidationVerified"])
        self.assertTrue(report["privateReviewOnly"])
        self.assertFalse(report["publicationEligible"] or report["backtestEligible"])

    def test_no_proxy_figures_and_no_division_by_zero(self):
        facts = dict(assets="100", equity="40", parentNetIncome="10", operatingCashFlow="5",
                     revenueFromContracts="90", operatingIncome="11")
        case, = self.review(dict(self.row, metrics=facts))["cases"]
        self.assertEqual(case["derived"], {})
        self.assertEqual(case["holds"]["balance"], "missing_liabilities")
        self.assertNotIn("liabilities", case["reported"])
        for patch, reason in ((dict(revenue="0"), "nonpositive_revenue"),
                              (dict(revenueFromContracts="49"), "competing_revenue")):
            case, = self.review(dict(self.row, metrics=dict(self.facts, **patch)))["cases"]
            self.assertEqual(case["holds"]["operatingMarginPct"], reason)
            self.assertNotIn("operatingMarginPct", case["derived"])
        case, = self.review(dict(self.row, metrics=dict(self.facts, equity="0", operatingIncome="0")))["cases"]
        self.assertEqual(case["holds"]["balance"], "residual")
        self.assertEqual(case["derived"]["operatingMarginPct"], "0.00")

    def test_incompatible_or_untrusted_sources_hold_the_entire_period(self):
        for change in (dict(metrics=dict(self.facts, assets="12.26")), dict(currency="DKK"),
                       dict(consolidationVerified=True), dict(withdrawn=True), dict(unit="EUR"),
                       dict(filings=[dict(self.link, published=None)]),
                       dict(filings=[dict(self.link, available="2026-06-02")]),
                       dict(filings=[dict(self.link, available="2026-03-15")]),
                       dict(filings=[dict(self.link, url=self.link["url"]+"?x")]),
                       dict(filings=[dict(self.link, revoked=True)])):
            self.assertFalse(self.review(self.row, dict(self.row, **change))["cases"])
        self.assertFalse(self.review(self.row, dict(self.row, issuerLei="213800VGJC18MRKMZC33"))["cases"])

    def test_revision_chains_are_specific_to_each_filing_country(self):
        first = self.link
        next_one = dict(first, url=first["url"][:-1]+"1", available="2026-03-16")
        other = dict(first, url=first["url"].replace("-NL-", "-NO-"))
        case, = self.review(dict(self.row, filings=[other, next_one, first]))["cases"]
        self.assertEqual((case["available"], len(case["receipts"])), ("2026-03-16", 3))
        self.assertFalse(self.review(dict(self.row, filings=[other, next_one]))["cases"])
        self.assertFalse(self.review(dict(self.row, filings=[first, dict(next_one, available="2026-03-13")]))["cases"])

    def test_retained_review_does_not_change_history(self):
        def load(name):
            return json.loads((ROOT / "data" / (name+".json")).read_bytes())
        doc = load("fundamentals-esef-v1")
        args = dict(as_of=doc["asOf"], statements=doc["companies"])
        before = esef_history_coverage(**args)
        result = self.check(**args, coverage=load("listing-coverage-v1")["records"],
                            registry=load("registry-isin-v1")["records"])
        self.assertEqual(before, esef_history_coverage(**args))
        counts = result["counts"]
        self.assertLessEqual(counts["dated"], before["issuer_periods"])
        self.assertEqual(counts["periods"], counts["dated"] + counts["availabilityOnly"])
        self.assertEqual(counts["periods"] + counts["heldPeriods"],
                         len({(r["issuerLei"], r["periodEnd"]) for r in doc["companies"]}))
        for case in result["cases"]:
            self.assertTrue(all((r["published"] is None) == (case["basis"] == "availability_only")
                                for r in case["receipts"]))


class TrackedStatementReviewTests(unittest.TestCase):
    def setUp(self):
        from financial_history import review_tracked_statements
        self.check = review_tracked_statements
        fixture = EuropeanStatementReviewTests()
        fixture.setUp()
        fixture.facts["cash"] = "2"
        self.row = fixture.row
        listing = fixture.row["listingIds"][0]
        self.company = dict(id=listing, listingIds=[listing], isin="NL0000334118", mic="XAMS", kind="listed")
        self.cover = dict(id=listing, mic="XAMS", isin=self.company["isin"], figi="BBG000000000")
        self.ref = dict(listingId=listing, registryMic="XAMS", isin=self.company["isin"], lei=fixture.lei,
                        status="verified", currency="EUR", checkedAt="2026-04-01", figi=self.cover["figi"])
        self.inputs = dict(as_of="2026-06-01", statements=[self.row], directory=[self.company],
                           registry=[self.ref], coverage=[self.cover])
        self.pin = dict(listingId=listing, isin=self.ref["isin"], mic="XAMS", lei=fixture.lei,
                        verified=True, periodStart="2025-01-01", periodEnd="2025-12-31", currency="EUR")
        doc = dict(self.pin, scope="consolidated", sha256="a"*64, url="https://example.org/annual.pdf",
                   published="2026-03-13", observed="2026-04-01", kind="annual_report")
        stored = {k: doc[k] for k in ("isin", "periodStart", "periodEnd", "currency", "sha256", "url", "published")}
        amounts = dict(assets="12.25", liabilities="14.25", equity="-2", operatingCashFlow="-11",
                       netIncome="-2.50", revenue="50", cash="2")
        identity = {k: doc[k] for k in ("listingId", "isin", "mic", "lei", "scope", "sha256")}
        lines = [dict(identity, metric=k, unit="EUR", reported=v, scale=0, decimals=len(v.partition(".")[2]),
                      start=self.pin["periodStart"] if k in ("revenue", "operatingCashFlow", "netIncome") else None,
                      end=self.pin["periodEnd"], locator="page 42 line "+str(i), basis="reported_total", verified=True)
                 for i,(k,v) in enumerate(amounts.items(), 1)]
        self.proof = dict(pin=self.pin, document=doc, stored=dict(stored, amounts=amounts), lines=lines)

    def test_single_proof_only_and_private_output(self):
        self.assertEqual(self.check(**self.inputs)["counts"], {"need_statement_proof": 1})
        result = self.check(**self.inputs, proofs=[self.proof])
        self.assertEqual(result["counts"], {"matched_for_review": 1})
        self.assertTrue(result["privateReviewOnly"])
        self.assertFalse(result["publicationEligible"] or result["backtestEligible"])
        self.assertNotIn("12.25", json.dumps(result))
        self.assertNotIn("annual.pdf", json.dumps(result))
        for proofs in ([self.proof]*2, [dict(self.proof, lines=self.proof["lines"][:-1])]):
            self.assertNotIn("matched_for_review", self.check(**self.inputs, proofs=proofs)["counts"])

    def test_wrong_class_or_identity(self):
        for field, value in (("directory", [self.company]*2), ("directory", [dict(self.company, id="other")]),
                             ("registry", [dict(self.ref, checkedAt="2026-07-01")]),
                             ("coverage", [dict(self.cover, figi="OTHER")])):
            result = self.check(**dict(self.inputs, **{field:value}), proofs=[self.proof])
            self.assertEqual(result["counts"], {"verify_primary_identity": 1})

    def test_malformed_or_conflicting_evidence(self):
        from copy import deepcopy
        for section, k, v in (("pin", "listingId", "ref:XAMS:OTHER"), ("pin", "verified", 1),
                              ("document", "published", "2026-03-14"), ("document", "scope", "parent_only"),
                              ("document", "observed", "2026-07-01"), ("stored", "currency", "USD"),
                              ("stored", "sha256", "b"*64), ("line", "end", "2024-12-31"),
                              ("line", "verified", False), ("line", "locator", "unknown"),
                              ("line", "scale", 3), ("line", "decimals", 0)):
            proof = deepcopy(self.proof)
            target = proof["lines"][0] if section == "line" else proof[section]
            target[k] = v
            with self.subTest(field=k):
                self.assertNotIn("matched_for_review", self.check(**self.inputs, proofs=[proof])["counts"])
        self.proof["document"]["url"] = self.proof["stored"]["url"] = self.row["filings"][0]["url"]
        self.assertEqual(self.check(**self.inputs, proofs=[self.proof])["counts"], {"verify_source_or_identity": 1})

    def test_tagged_lines_must_match_directly(self):
        self.row["metrics"]["netIncome"] = "10"
        self.assertEqual(self.check(**self.inputs, proofs=[self.proof])["counts"], {"different_reported_amount": 1})
        self.row["metrics"].pop("cash")
        self.assertEqual(self.check(**self.inputs, proofs=[self.proof])["cases"][0]["missing"], ["cash"])

    def test_no_cross_filing_or_reconstructed_statement(self):
        self.row["filings"].append(dict(self.row["filings"][0], url=self.row["filings"][0]["url"][:-1]+"1"))
        self.assertEqual(self.check(**self.inputs, proofs=[self.proof])["counts"], {"resolve_filing_versions": 1})
        self.row["filings"].pop()
        self.row["metrics"]["assets"] = "12.26"
        self.assertEqual(self.check(**self.inputs, proofs=[self.proof])["counts"], {"verify_balance": 1})
        self.row["metrics"].pop("liabilities")
        self.row["metrics"].pop("netIncome")
        self.assertNotIn("matched_for_review", self.check(**self.inputs, proofs=[self.proof])["counts"])

    def test_one_conflict_blocks_remaining_lines_and_unknown_periods(self):
        self.proof["lines"].append(dict(self.proof["lines"][0], reported="12.24", locator="page 43 line 1"))
        self.assertNotIn("matched_for_review", self.check(**self.inputs, proofs=[self.proof])["counts"])
        self.proof["pin"] = dict(self.pin, periodEnd="2024-12-31")
        with self.assertRaises(ValueError):
            self.check(**self.inputs, proofs=[self.proof])

    def test_prioritize_complete_candidates_before_incomplete_ones(self):
        row = dict(self.row, periodStart="2024-01-01", periodEnd="2024-12-31",
                   metrics={k:v for k,v in self.row["metrics"].items() if k != "cash"},
                   filings=[dict(f, url=f["url"].replace("2025", "2024")) for f in self.row["filings"]])
        result = self.check(**dict(self.inputs, statements=[row, self.row]))
        self.assertEqual([c["reason"] for c in result["cases"]],
                         ["need_statement_proof", "missing_reported_lines"])
