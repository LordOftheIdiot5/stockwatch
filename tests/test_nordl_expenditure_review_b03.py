import sys,unittest
from datetime import timedelta,datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_expenditure_review_b03 as m
class Review(unittest.TestCase):
    def test_actual_review(self):
        # This test exercises the actual retained snapshot, not a historical replay.
        index,_,_=m.base.load(m.ROOT/"data/sec-companyfacts/index.json")
        seed,_,_=m.base.load(m.ROOT/"docs/research/b03-expenditure-review.json")
        as_of=max(m.base.day(index["lastAttempt"][:10]),m.base.day(seed["reviewed"]))
        self.assertLessEqual(as_of,datetime.now(timezone.utc).date())
        d=m.review(m.ROOT,as_of)
        self.assertEqual(len(d["rows"]),9)
        self.assertEqual(len({x["scope"] for x in d["rows"]}),3)
        self.assertTrue(all(not x["admitted"] for x in d["rows"]))
        self.assertTrue(all(x["selectedCapexMissing"] for x in d["rows"]))
        self.assertFalse(d["normalizedStatements"])
        self.assertFalse(d["publicPublication"])
    def test_reject_older_as_of(self):
        index,_,_=m.base.load(m.ROOT/"data/sec-companyfacts/index.json")
        earlier=m.base.day(index["lastAttempt"][:10])-timedelta(days=1)
        with self.assertRaisesRegex(ValueError,"index newer than as-of|review version/date"):
            m.review(m.ROOT,earlier)
if __name__=="__main__":unittest.main()
