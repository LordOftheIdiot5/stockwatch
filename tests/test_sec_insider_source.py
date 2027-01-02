import sys,tempfile,unittest,zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from sec_insider_source import inspect,REQUIRED
A="0000000001-26-000001"
def fixture(p,orphan=False):
    data={"SUBMISSION":[[A,"4","1"]],"NONDERIV_TRANS":[["0000000002-26-000001" if orphan else A,"1","Common stock","19-AUG-2026","P","A","2","20"],[A,"2","Common stock","19-AUG-2026","G","D","3","0"]],"DERIV_TRANS":[[A,"1","19-AUG-2026","M","A"]]}
    with zipfile.ZipFile(p,"w") as z:
        for name,rs in data.items():
            z.writestr(name+".tsv",chr(9).join(REQUIRED[name].split())+chr(10)+chr(10).join(chr(9).join(x) for x in rs)+chr(10))
class InsiderTests(unittest.TestCase):
    def test_code_and_exact_issuer(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"x.zip";fixture(p)
            r=inspect(p,{"0000000001"})
            self.assertEqual(r["matchedIssuers"],1);self.assertEqual(r["counts"]["matchedReportedPurchaseRows"],1)
            self.assertEqual(r["counts"]["matched:DERIV_TRANS"],1);self.assertEqual(r["publishedTransactions"],0)
            self.assertEqual(inspect(p,{"0000000002"})["matchedIssuers"],0)
    def test_orphan_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"x.zip";fixture(p,True)
            with self.assertRaises(ValueError):inspect(p,{"0000000001"})

class SubmissionReview(unittest.TestCase):
    def setUp(self):
        self.src = "https://data.sec.gov/submissions/CIK0000000012.json"
        self.g = dict(cik="0000000012",source=self.src,identityReviewed=True,retention=True,
                      privateReview=True,paused=False,validFrom="2026-01-01T00:00:00Z",validUntil="2027-01-01T00:00:00Z")
        self.old = (A,"4","2026-09-01T11:30:00Z","2026-09-01","2026-08-31")
        self.baseline = self.review([self.old])
        self.prev = self.baseline["state"]

    def review(self,rows,prev=None,**patch):
        from sec_insider_source import private_submission_review
        data = {key:list(values) for key,values in zip(
            ("accessionNumber","form","acceptanceDateTime","filingDate","reportDate"),zip(*rows))}
        data.update(patch)
        r = private_submission_review(dict(cik="0000000012",filings=dict(recent=data)),source=self.src,
                      grant=self.g,as_of="2026-09-01T15:00:00Z",previous=prev)
        self.assertFalse(r["alerts"] or r["publicationAllowed"] or r["collectionAllowed"])
        return r

    def test_overlapping_and_same_time(self):
        self.assertEqual(self.baseline["leads"],[])
        rows = [self.old]+[("0000000009-26-00000"+str(i),f,*self.old[2:])
                           for i,f in enumerate(("4","4/A","SCHEDULE 13G","SC 13D/A","13F-HR","8-K"))]
        q = self.review(rows+rows,self.prev)
        self.assertEqual(len(q["leads"]),5)
        self.assertEqual(sum(r["amendment"] for r in q["leads"]),2)
        self.assertEqual({r["category"] for r in q["leads"]},{"manager_snapshot","ownership_threshold","ownership_or_joint"})
        self.assertFalse(self.review(rows,q["state"])["leads"])

    def test_incomplete_and_conflicting(self):
        for patch in [dict(form=[]),dict(filingDate=["2026-02-30"]),dict(accessionNumber=["bad"])]:
            with self.assertRaises(ValueError):
                self.review([self.old],self.prev,**patch)
        modified = (A,"4/A",*self.old[2:])
        with self.assertRaises(ValueError):
            self.review([self.old,modified],self.prev)
        for rows in [[modified],[("0000000019-26-000019",*self.old[1:])],
                     [self.old,("0000000019-26-000019","4","2026-09-01T10:00:00Z",*self.old[3:])]]:
            self.assertNotIn("state",self.review(rows,self.prev))

    def test_permissions(self):
        base = self.g
        for delta in [dict(paused=True),dict(retention=False),dict(source=self.src+"?x"),
                      dict(validUntil="2026-09-01T15:00:00Z"),dict(cik="0000000013"),dict(grant="renewed")]:
            self.g = dict(base,**delta)
            self.assertEqual(self.review([self.old],self.prev)["status"],"held")
