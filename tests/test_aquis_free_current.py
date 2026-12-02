import sys,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import aquis_free_current as a
NOW=datetime(2026,12,2,12,tzinfo=timezone.utc)
ID="ref:XHEL:EX"
ROW={"listingId":ID,"isin":"FI0009000681","mic":"XHEL","currency":"EUR","executionMic":"AQEU","kind":"alternate_venue_last_continuous_trade","price":"4.50000","date":"2026-12-01","tradeTime":"2026-12-01T15:00:00+00:00","publicationTime":"2026-12-01T15:00:01+00:00"}
class Free(unittest.TestCase):
 def test_scope(self):
  d=a.project([ROW],{ID:{"mic":"XHEL"}},NOW)
  self.assertEqual(d["rows"][0]["price"],"4.50000")
  self.assertFalse(d["rows"][0]["officialClose"])
  self.assertEqual(d["scope"],a.SCOPE)
 def test_expiry_duplicate_and_identity(self):
  for rows,now in [([ROW],NOW+timedelta(days=2)),([ROW,ROW],NOW),([dict(ROW,currency="SEK")],NOW),([dict(ROW,executionMic="AQEA")],NOW)]:
   with self.assertRaises(ValueError):a.project(rows,{ID:{"mic":"XHEL"}},now)
 def test_no_pr_write(self):
  with self.assertRaises(ValueError):a.publish({},{"GITHUB_REF":"refs/pull/1/merge","GITHUB_EVENT_NAME":"pull_request"})
if __name__=="__main__":unittest.main()
