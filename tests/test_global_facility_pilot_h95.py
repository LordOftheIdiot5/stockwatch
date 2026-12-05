import hashlib,json,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class Test(unittest.TestCase):
 def test_source_receipt(self):
    raw=(ROOT/"data/global-facilities-h95-pilot.json").read_bytes()
    self.assertTrue(raw.endswith(b"\n"))
    self.assertEqual(hashlib.sha256(raw[:-1]).hexdigest(),"c533a81ada3c2aadadcb800820e83f525e4eeec5dfe6181a7010edef72679dc6")
    d=json.loads(raw);rows=[[d["strings"][i] for i in r] for r in d["records"]]
    self.assertEqual(len(rows),1768);self.assertEqual(len({r[1] for r in rows}),1518)
    self.assertEqual(len({r[0] for r in rows}),1768)
if __name__=="__main__":unittest.main()
