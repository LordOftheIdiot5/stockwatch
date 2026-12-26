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
 def test_expired_review_is_distinct_from_invalid_source(self):
  monday=NOW+timedelta(days=5)
  with self.assertRaises(a.ExpiredCandidates) as exc:a.project([ROW],{ID:{"mic":"XHEL"}},monday)
  self.assertEqual(exc.exception.count,1)
  self.assertEqual(exc.exception.dates,["2026-12-01"])
  for bad in (dict(ROW,price="0"),dict(ROW,publicationTime="2026-12-01T14:00:00+00:00")):
   with self.assertRaises(ValueError) as failure:a.project([bad],{ID:{"mic":"XHEL"}},monday)
   self.assertNotIsInstance(failure.exception,a.ExpiredCandidates)
  with self.assertRaises(ValueError) as failure:a.project([],{ID:{"mic":"XHEL"}},monday)
  self.assertNotIsInstance(failure.exception,a.ExpiredCandidates)
 def test_nordic_holiday_is_narrow_and_never_accepts_corrupt_source(self):
  from unittest.mock import patch
  known={ID:{"mic":"XHEL"}}
  mapping={("FI0009000681","EUR"):{"listingId":ID,"mic":"XHEL"}}
  now=datetime(2026,12,25,12,tzinfo=timezone.utc)
  summary={"tradeDate":"2026-12-24","candidateListings":0}
  with patch.object(a,"native_daily_candidates",return_value=([],summary)):
   with self.assertRaises(a.NordicHolidayHold):a.collect_splits(mapping,known,now,lambda url:b"data")
   with self.assertRaisesRegex(ValueError,"Nordic source has no candidates"):
    a.collect_splits(mapping,known,now+timedelta(days=3),lambda url:b"data")
  for bad in (dict(summary,tradeDate="2026-12-23"),dict(summary,invalidTimestamps=1)):
   with patch.object(a,"native_daily_candidates",return_value=([],bad)):
    with self.assertRaisesRegex(ValueError,"Nordic source has no candidates"):
     a.collect_splits(mapping,known,now,lambda url:b"data")
 def test_no_pr_write(self):
  with self.assertRaises(ValueError):a.publish({},{"GITHUB_REF":"refs/pull/1/merge","GITHUB_EVENT_NAME":"pull_request"})
 def test_optional_eu_splits(self):
  from unittest.mock import patch
  germany=dict(ROW,listingId="D",mic="XETR",isin="DE0005190003",currency="EUR")
  known={ID:{"mic":"XHEL"}, "D":{"mic":"XETR"}}
  mapping={("FI0009000681","EUR"):{"listingId":ID,"mic":"XHEL"},("DE0005190003","EUR"):{"listingId":"D","mic":"XETR"}}
  with patch.object(a,"native_daily_candidates",side_effect=[([ROW],{"tradeDate":"2026-12-01"}),([germany],{"tradeDate":"2026-12-01"})]):
   rows,stats=a.collect_splits(mapping,known,NOW,lambda url:b"data")
   self.assertEqual(len(rows),2)
   self.assertEqual(stats["XET"]["rows"],1)
  with patch.object(a,"native_daily_candidates",side_effect=[([ROW],{"tradeDate":"2026-12-01"}),([germany],{"tradeDate":"2026-11-30"})]):
   rows,stats=a.collect_splits(mapping,known,NOW,lambda url:b"data")
   self.assertEqual(len(rows),1)
   self.assertEqual(stats["XET"]["status"],"unavailable")
  def failed(url):
   if url!=a.EU_FILES["OTH"]:raise OSError("source unavailable")
   return b"data"
  with patch.object(a,"native_daily_candidates",return_value=([ROW],{"tradeDate":"2026-12-01"})):
   rows,stats=a.collect_splits(mapping,known,NOW,failed)
   self.assertEqual(len(rows),1)
   self.assertEqual(stats["XET"]["status"],"unavailable")
if __name__=="__main__":unittest.main()
