import io,sys,unittest,zipfile,tempfile,json
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from gleif_isin_lei import inspect,valid_lei,build
ISIN="NO0005052605"
LEI="5493001KJTIIGC8Y1R12"
def archive(text):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:z.writestr("mapping.csv",text)
    return b.getvalue()

class PrivateRosterTests(unittest.TestCase):
    def setUp(self):
        from gleif_isin_lei import review_roster
        self.base = dict(id="BASE", name="Base", mic="XOSL", isin=ISIN)
        self.first = dict(id="grid:XSTO:ISS", symbol="ISS", name="Issuer", mic="XSTO",
                          isin="SE0000108656", baselineMember=False,
                          identityStatus="source_linked_listing_reference", listingSource="https://example.org/item")
        self.second = dict(self.first, id="grid:XSTO:ISS2", symbol="ISS2", name="Preferred",
                           isin="SE0001449380", sameIssuerAs=self.first["id"])
        self.group = dict(alias=self.second["id"], anchor=self.first["id"], names=["Issuer","Preferred"])
        self.new = dict(id="listing:XHEL:TEST", symbol="TEST", name="Test", sector="Energy",
                        kind="listed", mic="XHEL", isin="FI4000586409", status="enabled", admittedGeneration=7)
        self.grid = dict(baselineCount=1, baselineInventory="data/listing-coverage-v1.json",
                         records=[self.first, self.second])
        self.inventory = dict(summary=dict(listings=1), records=[self.base], onboardingExcluded=["TEST.HE"])
        totals = dict(generation=7, total=4, listed=3, unlisted=1)
        self.registry = dict(signed=True, generation=7, companyCoverage=totals.copy(),
                             payloadHash="a"*64, baseline=dict(count=3), added=[self.new])
        def company(row, ids, members):
            return dict(id=ids[0], listingIds=ids, members=members, kind="listed",
                        mic=row["mic"], isin=row["isin"])
        self.directory = dict(generation=7, payloadHash="a"*64, coverage=totals.copy(),
                              listingEventsVersion=1, companies=[
            company(self.base, ["BASE"], []),
            company(self.first, [self.first["id"],self.second["id"]], []),
            company(self.new, ["TEST.HE"], [self.new["id"]]),
            dict(id="private", kind="unlisted", listingIds=[], members=[])])
        self.run_review = lambda: review_roster(self.inventory, self.grid, self.directory, self.registry, [self.group])

    def test_counts_issuers_once_without_combining_classes_or_changing_inputs(self):
        before = json.dumps([self.inventory,self.grid,self.directory,self.registry],sort_keys=True)
        result = self.run_review()
        self.assertEqual(result["eligibleIssuers"], 3)
        self.assertEqual(result["eligibleISINs"], 4)
        self.assertEqual(result["routes"], dict(baseline=1,grid=2,onboarding=1))
        self.assertEqual({r["issuer"] for r in result["records"] if r["source"]=="grid"}, {self.first["id"]})
        self.assertFalse(result["collectionEnabled"] or result["publicPublication"])
        self.assertEqual(before,json.dumps([self.inventory,self.grid,self.directory,self.registry],sort_keys=True))

    def test_retirement_excludes_only_the_named_listing(self):
        event = dict(listingId=self.second["id"],status="delisted")
        self.directory["companies"][1]["listingEvents"] = [event]
        result = self.run_review()
        self.assertEqual(result["routes"]["retired"],1)
        self.assertEqual(result["eligibleIssuers"],3)
        self.assertNotIn(self.second["id"], {r["listingId"] for r in result["records"]})
        event["listingId"]="BASE"
        with self.assertRaises(ValueError):
            self.run_review()

    def test_wrong_generation_alias_or_unverified_evidence_fails(self):
        from unittest.mock import patch
        for row, change in [
                (self.registry,dict(generation=6)),(self.registry,dict(signed=False)),
                (self.registry,dict(payloadHash="b"*64)),(self.new,dict(status="paused")),
                (self.new,dict(admittedGeneration=8)),(self.new,dict(mic="XSTO")),
                (self.new,dict(isin=ISIN)),(self.new,dict(symbol="OTHER")),
                (self.first,dict(identityStatus="unknown")),(self.first,dict(listingSource="")),
                (self.second,dict(sameIssuerAs=None)),(self.second,dict(isin=self.first["isin"])),
                (self.second,dict(isin=None)),(self.second,dict(disabled=True)),
                (self.inventory,dict(onboardingExcluded=[])),(self.group,dict(names=["Issuer","Other"]))]:
            with self.subTest(change=change), patch.dict(row,change), self.assertRaises(ValueError):
                self.run_review()

    def test_duplicate_admission_and_unreviewed_class_are_rejected(self):
        self.registry["added"].append(self.new.copy())
        with self.assertRaises(ValueError):
            self.run_review()
        self.registry["added"].pop()
        self.directory["companies"][1]["listingIds"].append("BASE")
        with self.assertRaises(ValueError):
            self.run_review()

class GLEIFTests(unittest.TestCase):
    def test_checksum_and_exact_match(self):
        self.assertTrue(valid_lei(LEI))
        d=inspect(archive("ISIN,LEI\n"+ISIN+","+LEI+"\n"+ISIN+","+LEI+"\n"),{ISIN:{"NHY.OL"},"US0378331005":{"AAPL"}})
        self.assertEqual(d["matchedISINs"],1);self.assertEqual(d["eligibleISINs"],2)
        self.assertEqual(next(r for r in d["records"] if r["isin"]==ISIN)["leis"],[LEI])
    def test_invalid_schema(self):
        with self.assertRaises(ValueError):inspect(archive("Ticker,Name\nA,Alpha\n"),{ISIN:{"x"}})
    def test_failure_retains_prior(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"data").mkdir()
            (root/"data/listing-coverage-v1.json").write_text(json.dumps({"records":[{"id":"a","isin":ISIN}]}))
            day=datetime(2026,11,19,tzinfo=timezone.utc)
            first=build(root,day,fetch=lambda url:archive("ISIN,LEI\n"+ISIN+","+LEI+"\n"))
            def fail(url):raise TimeoutError()
            with self.assertRaises(TimeoutError):build(root,datetime(2026,11,20,tzinfo=timezone.utc),fetch=fail)
            saved=json.loads((root/"data/gleif-isin-lei/index.json").read_text())
            self.assertEqual(saved["snapshot"],first["snapshot"])
            self.assertEqual(saved["status"],"retained_after_error")
