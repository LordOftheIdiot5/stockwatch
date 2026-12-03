import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from market_source_health_n56d import parse
class Health(unittest.TestCase):
 def test_paused(self):
  body='<title>Stockwatch Nordic delayed prices</title><p>Data Delayed 15 minutes · 0 eligible observations</p><p>Combined dated listing coverage:</p><p>no raw data or history</p><p role="status"><strong>Collector paused</strong> · No usable snapshot age · 241 collection targets (not price observations) · last cloud attempt 2026-12-03T11:00:00.000Z</p>'
  d=parse(body,503);self.assertEqual(d["state"],"Collector paused");self.assertEqual(d["targets"],241);self.assertEqual(d["eligible"],0);self.assertIsNone(d["snapshotAgeMinutes"])
  with self.assertRaises(ValueError):parse(body,200)
  with self.assertRaises(ValueError):parse(body.replace("Collector paused","Unknown state"),503)
if __name__=="__main__":unittest.main()
