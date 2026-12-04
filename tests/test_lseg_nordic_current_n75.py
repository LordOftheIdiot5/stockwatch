import sys,unittest
from datetime import datetime,timezone,date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from lseg_nordic_current_n75 import cohort,snapshot
from lseg_current_n75 import publish
NOW=datetime(2026,12,4,22,tzinfo=timezone.utc)
INV=[{"id":"a","mic":"XSTO","isin":"SE0000106270","priceDate":"2026-12-03"}]
ROW={"listingId":"a","isin":"SE0000106270","currency":"SEK","price":"123.45","date":"2026-12-04","tradeTime":"2026-12-04T16:00:00+00:00","publicationTime":"2026-12-04T16:00:01+00:00","executionMic":"SINT","publicationMic":"ECEU","kind":"observed_si_reported_trade","officialClose":False}
class Test(unittest.TestCase):
 def test_stable_even_if_already_covered(self):
    target=cohort(INV,[],["a"])
    self.assertEqual(target,{("SE0000106270","SEK"):"a"})
    self.assertEqual(snapshot([dict(ROW)],target,INV,date(2026,12,4),NOW)["rows"][0]["mic"],"XSTO")
 def test_scope(self):
    target=cohort(INV,[],["a"])
    for row in (dict(ROW,executionMic="XSTO"),dict(ROW,officialClose=True),dict(ROW,currency="EUR")):
        with self.assertRaises(ValueError):snapshot([row],target,INV,date(2026,12,4),NOW)
    with self.assertRaises(ValueError):cohort(INV,[],["unknown"])
    with self.assertRaises(ValueError):publish({},{"GITHUB_REF":"refs/pull/372/merge"},key="lseg-nordic-current/v1/latest.json")
if __name__=="__main__":unittest.main()
