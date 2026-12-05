import sys,unittest
from datetime import datetime,timezone,date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from lseg_current_n75 import snapshot,publish
NOW=datetime(2026,12,4,20,tzinfo=timezone.utc)
TARGET={"GB0007980591":"ref:XLON:BP/"}
ROW={"listingId":"ref:XLON:BP/","isin":"GB0007980591","mic":"XLON","currency":"GBP","price":"4.1234","date":"2026-12-04","tradeTime":"2026-12-04T16:29:00+00:00","publicationTime":"2026-12-04T16:30:01+00:00","kind":"observed_xlon_sampled_last_trade","officialClose":False}
class Test(unittest.TestCase):
 def test_shape(self):
    doc=snapshot([ROW],TARGET,date(2026,12,4),NOW,13);self.assertEqual(doc["rows"],[ROW]);self.assertEqual(doc["scope"],"free_informational_current_display")
 def test_scope_and_duplicates(self):
    for rows in ([ROW,ROW],[dict(ROW,currency="GBX")],[dict(ROW,officialClose=True)],[dict(ROW,isin="GB0009895292")],[dict(ROW,publicationTime=NOW.isoformat())]):
        with self.assertRaises(ValueError):snapshot(rows,TARGET,date(2026,12,4),NOW,13)
 def test_no_pr_publish(self):
    with self.assertRaises(ValueError):publish({},{"GITHUB_REF":"refs/pull/369/merge","GITHUB_EVENT_NAME":"pull_request"})
if __name__=="__main__":unittest.main()
