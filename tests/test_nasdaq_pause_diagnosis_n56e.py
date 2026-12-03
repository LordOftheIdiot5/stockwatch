import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from nasdaq_pause_diagnosis_n56e import project
class Diagnosis(unittest.TestCase):
 def test_sanitized(self):
  d=project({"status":"navigation_timeout","revision":"navigation-timeout-v3","paused":True,"checkedAt":"2026-12-02T08:02:48Z","stage":"navigation","completed":0,"errorKind":"timeout","raw":"secret","price":123,"message":"private"})
  self.assertEqual(d["status"],"navigation_timeout");self.assertEqual(d["completed"],0);self.assertTrue(d["paused"])
  self.assertNotIn("raw",d);self.assertNotIn("price",d);self.assertNotIn("message",d)
 def test_unrecognized(self):
  self.assertEqual(project({"status":"secret","revision":"secret","portalHttp":999,"completed":True}),{"status":"unrecognized","revision":"unrecognized","paused":False})
if __name__=="__main__":unittest.main()
