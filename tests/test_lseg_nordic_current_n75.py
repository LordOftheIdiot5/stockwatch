import sys,unittest,io,gzip
from unittest.mock import Mock
from datetime import datetime,timezone,date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from lseg_nordic_current_n75 import cohort,snapshot,merge_current,failure_metadata,read_eceu
from lseg_current_n75 import publish
from lseg_nordic_eligible_n75 import eligible
NOW=datetime(2026,12,4,22,tzinfo=timezone.utc)
INV=[{"id":"a","mic":"XSTO","isin":"SE0000106270","priceDate":"2026-12-03"}]
ROW={"listingId":"a","isin":"SE0000106270","currency":"SEK","price":"123.45","date":"2026-12-04","tradeTime":"2026-12-04T16:00:00+00:00","publicationTime":"2026-12-04T16:00:01+00:00","executionMic":"SINT","publicationMic":"ECEU","kind":"observed_si_reported_trade","officialClose":False}
class Test(unittest.TestCase):
 def test_decompression_limits_distinct(self):
    with self.assertRaisesRegex(ValueError,"decompressed size limit"):
        eligible(gzip.compress(b"abcd\n"),{},"ECEU",date(2026,12,4),NOW,max_decompressed_bytes=4)
    with self.assertRaisesRegex(ValueError,"decompressed line limit"):
        eligible(gzip.compress(b"a"*32769+b"\n"),{},"ECEU",date(2026,12,4),NOW)
    with self.assertRaisesRegex(ValueError,"decompression limit"):
        eligible(b"",{},"ECEU",date(2026,12,4),NOW,max_decompressed_bytes=1024*1024*1024+1)
 def test_bounded_download(self):
    url="https://dmd.lseg.com/example"
    for payload,reason in [(b"", "empty source"),(b"12345","compressed source exceeds limit"),(b"1234",None)]:
        response=io.BytesIO(payload);response.status=200;response.geturl=lambda:url
        opener=Mock();opener.open.return_value=response
        if reason:
            with self.assertRaisesRegex(ValueError,reason):read_eceu(url,4,opener=opener)
        else:self.assertEqual(read_eceu(url,4,opener=opener),payload)
        opener.open.assert_called_once()
    opener=Mock()
    with self.assertRaises(ValueError):read_eceu("https://example.com/file",4,opener=opener)
    opener.open.assert_not_called()
 def test_failure_metadata(self):
    self.assertEqual(failure_metadata(ValueError('source size'),'download'),{'stage':'download','type':'ValueError','reason':'source size'})
    self.assertEqual(failure_metadata(ValueError('private signed URL'),'parse'),{'stage':'parse','type':'ValueError','reason':'unclassified'})
    self.assertEqual(failure_metadata(KeyError('private token'),'unexpected'),{'stage':'unknown','type':'KeyError','reason':'unclassified'})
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
 def test_absent_only_fallback(self):
    target=cohort(INV,[],["a"])
    prior=snapshot([dict(ROW)],target,INV,date(2026,12,4),NOW)
    later=NOW+__import__("datetime").timedelta(days=1)
    empty=snapshot([],target,INV,date(2026,12,5),later)
    report={"matchedListings":[],"blockedListings":[],"ambiguousListings":[]}
    d,n=merge_current(empty,prior,report,target,INV,later)
    self.assertEqual(n,1);self.assertEqual(d["rows"][0]["date"],"2026-12-04")
    for field in report:
        self.assertEqual(merge_current(empty,prior,{**report,field:["a"]},target,INV,later)[0]["rows"],[])
    expired=NOW+__import__("datetime").timedelta(days=5)
    self.assertEqual(merge_current(snapshot([],target,INV,date(2026,12,9),expired),prior,report,target,INV,expired)[0]["rows"],[])
 def test_session_regression(self):
    target=cohort(INV,[],["a"])
    prior=snapshot([dict(ROW)],target,INV,date(2026,12,4),NOW)
    with self.assertRaises(ValueError):merge_current(snapshot([],target,INV,date(2026,12,3),NOW),prior,{"matchedListings":[],"blockedListings":[],"ambiguousListings":[]},target,INV,NOW)
if __name__=="__main__":unittest.main()
