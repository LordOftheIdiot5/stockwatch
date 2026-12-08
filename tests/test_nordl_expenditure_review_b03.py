import sys,unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_expenditure_review_b03 as m
class Review(unittest.TestCase):
    def test_actual_review(self):
        d=m.review(m.ROOT,date(2026,12,8))
        self.assertEqual(len(d["rows"]),9)
        self.assertEqual(len({x["scope"] for x in d["rows"]}),3)
        self.assertTrue(all(not x["admitted"] for x in d["rows"]))
        self.assertTrue(all(x["selectedCapexMissing"] for x in d["rows"]))
        self.assertFalse(d["normalizedStatements"])
        self.assertFalse(d["publicPublication"])
if __name__=="__main__":unittest.main()
