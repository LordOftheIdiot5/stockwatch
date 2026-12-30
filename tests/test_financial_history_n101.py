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


if __name__=="__main__":unittest.main()
