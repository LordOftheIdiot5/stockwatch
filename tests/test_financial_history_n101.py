import sys,unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from financial_history_n101 import review,scope,source_url
CIK="0001045810";ACC="0001045810-26-000001"
def fact(tag,value,start="2025-01-01",end="2025-12-31",filed="2026-02-01",acc=ACC,form="10-K"):
    return {"tag":tag,"value":value,"unit":"USD","start":start,"end":end,"filed":filed,"accession":acc,"form":form,"sourceUrl":source_url(CIK,acc)}
def run(xs):
    return review(CIK,{str(i):x for i,x in enumerate(xs)},date(2026,12,5))[0]
class Test(unittest.TestCase):
 def test_same_filing_derived(self):
    a=run([fact("Revenues",100),fact("OperatingIncomeLoss",20),fact("NetCashProvidedByUsedInOperatingActivities",30),fact("PaymentsToAcquirePropertyPlantAndEquipment",10)])[0]
    self.assertEqual((a["revenue"],a["operatingMarginPct"],a["freeCashFlow"]),(100,20,20))
 def test_no_mixed_filing(self):
    a=run([fact("Revenues",100),fact("OperatingIncomeLoss",20,acc="0001045810-26-000002")])
    self.assertIsNone(next(x for x in a if x["revenue"]==100)["operatingMarginPct"])
 def test_no_inferred_quarter(self):
    self.assertEqual(scope(fact("Revenues",100,start="2025-01-01",end="2025-06-30",form="10-Q")),"other-duration")
    self.assertEqual(run([fact("Revenues",100,start="2025-01-01",end="2025-06-30",form="10-Q")]),[])
 def test_conflicting_revenue_and_future(self):
    x=run([fact("Revenues",100),fact("RevenueFromContractWithCustomerExcludingAssessedTax",110),fact("NetIncomeLoss",10)])
    self.assertIsNone(x[0]["revenue"]);self.assertTrue(x[0]["revenueConflict"])
    self.assertEqual(run([fact("Revenues",100,filed="2027-01-01")]),[])
 def test_diluted_eps_and_period_end(self):
    eps=dict(fact("EarningsPerShareDiluted",0),unit="USD/shares")
    row=run([eps,fact("Revenues",0),fact("Assets",10,start=None),fact("Assets",9,start=None,end="2024-12-31"),
             fact("Liabilities",2,start=None,acc="0001045810-26-000002")])[0]
    self.assertEqual((row["dilutedEps"],row["balance"]["Assets"],row["revenue"]),(0,10,0))
    self.assertIsNone(row["operatingMarginPct"])
    self.assertIsNone(row["balance"]["Liabilities"])
 def test_eps_guard(self):
    eps=dict(fact("EarningsPerShareDiluted",-0.25),unit="USD/shares")
    self.assertEqual(run([eps])[0]["dilutedEps"],-0.25)
    self.assertEqual(run([dict(eps,form="10-K/A")]),[])
    self.assertEqual(run([dict(eps,unit="USD")]),[])
    row=run([fact("Revenues",1),eps,dict(eps,value=3),fact("Assets",1,start=None),fact("Assets",2,start=None)])[0]
    self.assertIsNone(row["dilutedEps"])
    self.assertIsNone(row["balance"]["Assets"])
 def test_bad_source(self):
    x=fact("Revenues",100);x["sourceUrl"]="https://example.com"
    with self.assertRaises(ValueError):run([x])


class AnnualBalanceReviewTests(unittest.TestCase):
    def setUp(self):
        from financial_history import review_annual_balance
        self.review = review_annual_balance
        self.identity = dict(listingId="ref:XOSL:TEST", isin="NO0010063308", mic="XOSL",
                             lei="549300IM1QSBY4SLPM26", scope="consolidated", sha256="a"*64)
        self.doc = dict(self.identity, verified=True, url="https://issuer.invalid/report.pdf",
                        kind="annual_report", published="2026-03-01", observed="2026-12-30",
                        currency="NOK", periodStart="2025-01-01", periodEnd="2025-12-31")
        self.rows = [dict(self.identity, metric=metric, amount=amount, unit="NOK", scale=0,
                          start="2025-01-01" if metric == "netIncome" else None,
                          end="2025-12-31", locator="page 60, "+metric, decimals=-3)
                     for metric, amount in zip(("assets", "equity", "liabilities", "netIncome"),
                                               ("100000", "40000", "60000", "0"))]

    def assess(self, rows=None, **doc):
        return self.review(as_of="2026-12-30", document=dict(self.doc, **doc),
                           facts=self.rows if rows is None else rows)

    def test_five_nonzero_differences_are_held_without_plugging(self):
        for asset, precision, expected, difference in [
                ("101000", -3, "possible_rounding", "1000"),
                ("99000", -3, "possible_rounding", "-1000"),
                ("102000", -3, "unresolved", "2000"),
                ("99000", "INF", "unresolved", "-1000"),
                ("100000.01", 2, "possible_rounding", "0.01")]:
            with self.subTest(asset=asset, precision=precision):
                rows = [dict(r, decimals=precision) for r in self.rows]
                rows[0]["amount"] = asset
                out = self.assess(rows)
                self.assertEqual((out["balanceStatus"], out["difference"]), (expected, difference))
                self.assertEqual(out["holds"], [expected])
                self.assertEqual(out["metrics"]["assets"], asset)
                self.assertEqual(out["observations"], rows)

    def test_exact_and_zero_with_explicit_precision(self):
        out = self.assess()
        self.assertEqual(out["balanceStatus"], "exact")
        self.assertEqual(out["roundingBound"], "1500")
        self.assertEqual(out["metrics"]["netIncome"], "0")
        self.assertTrue(out["reviewRequired"])
        self.assertFalse(out["publicPublication"])
        self.assertEqual(out["holds"], [])
        self.assertEqual(out["document"], self.doc)
        rows = [dict(r, decimals="INF") for r in self.rows]
        rows[0]["amount"] = "999999999999999999.000000000001"
        rows[1]["amount"] = "999999999999939999"
        self.assertEqual(self.assess(rows)["difference"], "0.000000000001")

    def test_partial_conflict_and_parent_are_distinct(self):
        self.assertEqual(self.assess([])["holds"], ["incomplete"])
        self.assertEqual(self.assess(self.rows[:2])["balanceStatus"], "unavailable")
        parent = dict(self.rows[3], metric="parentNetIncome")
        self.assertEqual(self.assess(self.rows[:3]+[parent])["missing"], ["netIncome"])
        self.assertEqual(self.assess([dict(r, scope="parent_only") for r in self.rows],
                                     scope="parent_only")["holds"], ["parent_only"])
        for change in (dict(amount="41000"), dict(decimals=0)):
            out = self.assess(self.rows+[dict(self.rows[1], **change)])
            self.assertEqual(out["conflicts"], ["equity"])
            self.assertNotIn("equity", out["metrics"])
            self.assertIsNone(out["difference"])
            self.assertEqual(len(out["observations"]), 5)
        self.assertEqual(self.assess(self.rows+[self.rows[1]])["balanceStatus"], "exact")

    def test_refuse_mixed_facts_unproved_precision_and_identity(self):
        for field, value in [("scope", "parent_only"), ("isin", "NO0010263023"), ("mic", "XSTO"),
                             ("listingId", "OTHER"), ("sha256", "b"*64), ("lei", "other"),
                             ("unit", "EUR"), ("scale", 3), ("scale", False), ("locator", ""),
                             ("amount", 0.0), ("amount", "1e3"), ("amount", "1.05"),
                             ("decimals", True), ("decimals", None), ("decimals", -12),
                             ("start", None), ("end", "2025-12-30"), ("held", True)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.assess(self.rows[:3]+[dict(self.rows[3], **{field:value})])
        for field, value in [("verified", False), ("revoked", True), ("kind", "quarterly"),
                             ("scope", "unknown"), ("published", "2025-01-01"), ("observed", "2027-01-01"),
                             ("periodStart", "2025-10-01"), ("url", "https://name@issuer.invalid/"),
                             ("sha256", "broken")]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.assess([], **{field:value})


    def extract(self, digest="a", rows=None, **overrides):
        doc = dict(self.doc, sha256=digest*64, **overrides)
        facts = [dict(row, sha256=doc["sha256"]) for row in (self.rows if rows is None else rows)]
        return dict(document=doc, facts=facts)

    def compare(self, *records):
        from financial_history import review_annual_documents
        return review_annual_documents(as_of="2026-12-30", records=records)

    def test_repeat_mirror_and_distinct_documents(self):
        import copy
        original = self.extract()
        mirror = self.extract(url="https://other.invalid/filing")
        second = self.extract("b")
        before = copy.deepcopy(original)
        result = self.compare(original, mirror, second, original)
        self.assertEqual(result, self.compare(second, mirror, original))
        self.assertEqual(original, before)
        self.assertEqual(result["documentCount"], 2)
        self.assertEqual(result["holds"], [])
        self.assertTrue(result["reviewRequired"])
        self.assertFalse(result["publicPublication"])
        zero = result["metrics"]["netIncome"]["variants"][0]
        self.assertEqual(zero["documents"], 2)
        self.assertEqual(len(zero["references"]), 3)
        self.assertEqual({r["amount"] for r in zero["references"]}, {"0"})

    def test_no_synthetic_complete_statement(self):
        a = self.extract(rows=self.rows[:2])
        b = self.extract("b", self.rows[2:])
        result = self.compare(a, b)
        self.assertEqual(result["holds"], ["incomplete", "split_statement"])
        self.assertEqual(self.compare(a)["missing"], ["liabilities", "netIncome"])
        self.assertNotIn("liabilities", self.compare(a)["metrics"])
        mixed = self.compare(a, self.extract())
        self.assertIn("inconsistent_extract", mixed["holds"])
        self.assertNotIn("split_statement", mixed["holds"])
        self.assertEqual(mixed, self.compare(self.extract(), a))

    def test_duplicate_and_independent_conflicts_stay_visible(self):
        for digest in ("a", "b"):
            for field, value in (("amount", "-1000"), ("decimals", -2)):
                other = self.extract(digest)
                other["facts"][-1][field] = value
                r = self.compare(self.extract(), other)
                self.assertEqual(r, self.compare(other, self.extract()))
                self.assertEqual(r["conflicts"], ["netIncome"])
                self.assertIn("conflict", r["holds"])
                self.assertEqual("inconsistent_extract" in r["holds"], digest == "a")
                self.assertEqual(len(r["metrics"]["netIncome"]["variants"]), 2)
        self.assertIn("inconsistent_extract", self.compare(
            self.extract(), self.extract(published="2026-03-02"))["holds"])

    def test_revalidate_inputs_and_refuse_mixed_evidence(self):
        for change in (dict(listingId="ref:XOSL:OTHER"), dict(scope="parent_only"),
                       dict(currency="USD"), dict(periodEnd="2025-12-30"), dict(verified=False)):
            with self.assertRaises(ValueError):
                self.compare(self.extract(), self.extract("b", [], **change))
        for batch in ([], [self.extract()]*33, [dict(self.extract(), verified=True)],
                      [dict(self.extract(), facts=[dict(self.rows[0], scale=3)])]):
            with self.assertRaises(ValueError):
                self.compare(*batch)
        self.assertIn("parent_only", self.compare(self.extract(rows=[], scope="parent_only"))["holds"])

    def test_keep_each_original_balance_hold(self):
        for amount, hold in [("101000", "possible_rounding"), ("102000", "unresolved")]:
            other = self.extract("b")
            other["facts"][0]["amount"] = amount
            r = self.compare(self.extract(), other)
            self.assertIn(hold, r["holds"])
            self.assertIn(hold, r["sources"][1]["holds"])
            self.assertEqual(r["conflicts"], ["assets"])



    def intake(self, *records, pin=None):
        from financial_history import audit_annual_intake
        return audit_annual_intake(as_of="2026-12-30", roster=[pin or self.pin()], records=records)["issuers"][0]

    def pin(self):
        return {k: self.doc[k] for k in ("listingId", "isin", "mic", "lei", "verified",
                                        "periodStart", "periodEnd", "currency")}

    def full(self):
        record = self.extract()
        for tag in ("revenue", "operatingCashFlow", "cash"):
            row = self.rows[0 if tag == "cash" else 3]
            record["facts"].append(dict(row, metric=tag, amount="1000", locator="p. 7, "+tag))
        return record

    def test_intake_handles_realistic_partial_receipts_without_inference(self):
        from unittest.mock import patch
        flat = dict(isin=self.doc["isin"], assets="100000", equity="40000", profit=0,
                    cfo=None, liabilities=None, notes="consolidated, currency and thousands")
        with patch("financial_history.review_annual_documents") as reconcile:
            case = self.intake(flat)
            reconcile.assert_not_called()
        self.assertEqual(case["observed"], ["assets", "equity", "netIncome"])
        self.assertEqual(case["eligible"], [])
        self.assertEqual(case["held"], case["observed"])
        self.assertIn("liabilities", case["missing"])
        self.assertIn("verify_scope", case["actions"])
        self.assertIn("verify_source", case["actions"])
        self.assertIn("verify_precision", case["actions"])
        self.assertIn("locate_facts", case["actions"])
        self.assertEqual(self.intake()["actions"], ["obtain_annual_statement"])
        self.assertEqual(self.intake(self.full(), pin=dict(self.pin(), verified=False))["eligible"], [])

    def test_intake_lead_roster_cannot_promote_even_validated_rows(self):
        pin = {k:self.doc[k] for k in ("isin", "mic", "lei")}
        case = self.intake(self.full(), pin=pin)
        self.assertIn("verify_roster", case["actions"])
        self.assertIsNone(case["reconciliation"])
        self.assertEqual(len(case["held"]), 7)
        from financial_history import audit_annual_intake
        second = dict(pin, isin="NO0010263023", lei="529900T8BM49AURSDO55")
        with self.assertRaisesRegex(ValueError, "multiple issuers"):
            audit_annual_intake(as_of="2026-12-30", roster=[pin,second], records=[
                dict(p, sha256="d"*64) for p in (pin,second)])

    def test_intake_full_facts_and_zero(self):
        import copy
        full = self.full()
        before = copy.deepcopy(full)
        case = self.intake(full, full)
        self.assertEqual(full, before)
        self.assertTrue(case["complete"])
        self.assertEqual(case["eligible"], case["observed"])
        self.assertIn("netIncome", case["eligible"])
        self.assertEqual(len(case["eligible"]), 7)
        self.assertEqual(case["reconciliation"]["documentCount"], 1)
        self.assertFalse(case["held"])
        self.assertFalse(case["actions"])
        core = self.intake(self.extract())
        self.assertEqual(len(core["eligible"]), 4)
        self.assertFalse(core["complete"])
        self.assertEqual(core["missing"], ["cash", "operatingCashFlow", "revenue"])

    def test_intake_requires_primary_identity_and_period(self):
        from financial_history import audit_annual_intake
        for change in (dict(lei="invalid"), dict(isin="NO0010063309"), dict(mic=""), dict(held=True), dict(currency="XXX")):
            with self.assertRaises(ValueError):
                self.intake(self.full(), pin=dict(self.pin(), **change))
        for roster in ([], [self.pin()]*2):
            with self.assertRaises(ValueError):
                audit_annual_intake(as_of="2026-12-30", roster=roster, records=[])
        with self.assertRaises(ValueError):
            self.intake(dict(isin="NO0010263023", assets="0"))
        for change in (dict(lei="invalid"), dict(mic="XSTO"), dict(listingId="OTHER"),
                       dict(periodEnd="2025-12-30"), dict(currency="USD"),
                       dict(verified=False), dict(observed="2027-01-01"), dict(held=True),
                       dict(sha256=None), dict(url="http://bad.invalid"), dict(kind="summary")):
            record = self.full()
            record["document"].update(change)
            case = self.intake(record)
            self.assertFalse(case["eligible"])
            self.assertIsNone(case["reconciliation"])

    def test_intake_excludes_mixed_scopes_and_invalid_lines(self):
        for change in (dict(scope="parent_only"), dict(unit="USD"), dict(decimals=None),
                       dict(locator=" "), dict(amount=True), dict(derived=True),
                       dict(scale=3), dict(scale=False), dict(dimensions=["parent"]),
                       dict(amount="100001"), dict(sha256="b"*64)):
            record = self.full()
            record["facts"][0].update(change)
            case = self.intake(record)
            self.assertFalse(case["eligible"])
            self.assertIsNone(case["reconciliation"])
        for scope in ("issuer_only", "parent_only", "continuing_operations"):
            record = self.full()
            for item in [record["document"]]+record["facts"]:
                item["scope"] = scope
            self.assertIn("verify_scope", self.intake(record)["actions"])
            self.assertFalse(self.intake(self.full(), record)["complete"])

    def test_intake_never_combines_or_prefers_partial_evidence(self):
        first, second = self.extract(), self.extract("b")
        first["facts"] = first["facts"][:2]
        second["facts"] = second["facts"][2:]
        split = self.intake(first, second)
        self.assertFalse(split["eligible"])
        self.assertIn("split_statement", split["actions"])
        self.assertEqual(split, self.intake(second, first))
        first, second = self.full(), self.full()
        first["facts"].pop()
        second["facts"].pop(4)
        second["document"]["sha256"] = "b"*64
        for row in second["facts"]:
            row["sha256"] = "b"*64
        combined = self.intake(first, second)
        self.assertFalse(combined["complete"])
        self.assertFalse(combined["eligible"])
        self.assertIn("verify_single_statement", combined["actions"])
        other = self.full()
        other["facts"][3]["amount"] = "-1000"
        self.assertIn("conflict", self.intake(self.full(), other)["actions"])
        self.assertFalse(self.intake(self.full(), other)["eligible"])
        off = self.full()
        off["facts"][0]["amount"] = "101000"
        self.assertIn("possible_rounding", self.intake(off)["actions"])
        self.assertFalse(self.intake(off)["eligible"])

    def statement(self):
        record = self.full()
        stored = {k:self.doc[k] for k in ("isin", "periodStart", "periodEnd", "currency",
                                           "sha256", "url", "published")}
        stored["amounts"] = {}
        for row in record["facts"]:
            amount = row.pop("amount")
            stored["amounts"][row["metric"]] = amount
            row.update(reported=str(int(amount)//1000), scale=3,
                       verified=True, basis="reported_total")
        return dict(as_of="2026-12-30", pin=self.pin(), document=record["document"],
                    stored=stored, lines=record["facts"])

    def test_statement_line_conversion_and_duplicate(self):
        from financial_history import review_reported_lines
        import copy
        args = self.statement()
        for row in args["lines"]:
            if row["metric"] == "operatingCashFlow":
                row.update(reported="-17.6", scale=6, decimals=-5)
                args["stored"]["amounts"]["operatingCashFlow"] = "-17600000"
        args["lines"].append(dict(args["lines"][0]))
        before = copy.deepcopy(args)
        result = review_reported_lines(**args)
        self.assertEqual(args, before)
        self.assertEqual(result["complete"], 1)
        self.assertFalse(result["publicPublication"])
        metrics = result["issuers"][0]["reconciliation"]["metrics"]
        self.assertEqual(metrics["operatingCashFlow"]["variants"][0]["references"][0]["amount"],
                         "-17600000.0")
        self.assertEqual(metrics["netIncome"]["variants"][0]["references"][0]["amount"], "0")
        self.assertEqual(len(metrics["assets"]["variants"][0]["references"]), 1)

    def test_statement_lines_partial_and_missing_total(self):
        from financial_history import review_reported_lines
        args = self.statement()
        args["lines"].pop()
        case = review_reported_lines(**args)["issuers"][0]
        self.assertEqual(case["missing"], ["cash"])
        self.assertEqual(len(case["eligible"]), 6)
        self.assertIn("cash", case["storedWithoutProof"])
        args["lines"].pop(2)
        case = review_reported_lines(**args)["issuers"][0]
        self.assertIn("liabilities", case["missing"])
        self.assertNotIn("liabilities", case["reconciliation"]["metrics"])
        self.assertFalse(case["eligible"])

    def test_statement_pin_and_source_bindings(self):
        from financial_history import review_reported_lines
        for where, change in (
                ("pin", {"verified":False}), ("pin", {"mic":"XSTO"}),
                ("document", {"observed":"2027-01-01"}), ("document", {"scope":"parent_only"}),
                ("document", {"verified":False}), ("stored", {"url":"https://mirror.invalid/report"}),
                ("stored", {"published":"2026-01-31"}), ("stored", {"currency":"USD"}),
                ("stored", {"periodEnd":"2024-12-31"}), ("stored", {"sha256":"b"*64}),
                ("stored", {"isin":"NO0010263023"}), ("stored", {"held":True})):
            args = self.statement()
            args[where].update(change)
            with self.subTest(where=where, change=change), self.assertRaises(ValueError):
                review_reported_lines(**args)

    def test_statement_line_precision_and_provenance(self):
        from financial_history import review_reported_lines
        for change in (dict(verified=False), dict(reported="100000"), dict(reported=100),
                       dict(reported="1e2"), dict(reported="100.00"), dict(scale=True),
                       dict(scale=12), dict(decimals=None), dict(decimals=False),
                       dict(locator=" "), dict(basis="derived"), dict(dimensions=["child"]),
                       dict(start="2025-01-01"), dict(end="2025-12-30"), dict(lei="wrong"),
                       dict(listingId="OTHER"), dict(scope="issuer_only"), dict(unit="USD"),
                       dict(sha256="b"*64), dict(metric="parentEquity")):
            args = self.statement()
            args["lines"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                review_reported_lines(**args)
        for value in (None, True, 100000.0, "100", "100001", "NaN"):
            args = self.statement()
            args["stored"]["amounts"]["assets"] = value
            with self.assertRaises(ValueError):
                review_reported_lines(**args)
        args = self.statement()
        args["lines"].append(dict(args["lines"][0], reported="99"))
        with self.assertRaises(ValueError):
            review_reported_lines(**args)

    def test_statement_rejects_placeholder_and_hidden_locators(self):
        from financial_history import review_reported_lines
        for locator in ("unknown", "Unknown!", "N/A", "n.a.", "-", "\u200b",
                        "p. 7\u200b", "not available", "..", "p.\t7", "?", "TBD"):
            args = self.statement()
            args["lines"][0]["locator"] = locator
            with self.subTest(locator=locator), self.assertRaises(ValueError):
                review_reported_lines(**args)

    def test_statement_conflicting_declared_precision_never_selected(self):
        from financial_history import review_reported_lines
        args = self.statement()
        args["lines"].append(dict(args["lines"][0], reported="100.0", decimals=-2,
                                  locator="p. 10, assets"))
        case = review_reported_lines(**args)["issuers"][0]
        self.assertIn("conflict", case["actions"])
        self.assertFalse(case["eligible"])
        self.assertEqual(case["reconciliation"]["conflicts"], ["assets"])

if __name__=="__main__":unittest.main()
