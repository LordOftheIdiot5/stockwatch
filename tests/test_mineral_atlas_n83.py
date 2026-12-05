import hashlib,json,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class Test(unittest.TestCase):
 def test_exact_snapshot(self):
    raw=(ROOT/"data/mineral-geography-n82.json").read_bytes()
    self.assertTrue(raw.endswith(b"\n"))
    self.assertEqual(hashlib.sha256(raw[:-1]).hexdigest(),"da531a7ebb1c399b437f931f5aecbf469ac3e303ef1d657b1a6589f285e28c6d")
    d=json.loads(raw)
    self.assertEqual(len(d["rows"]),2125)
    self.assertEqual(d["counts"],{"POINT":2121,"POLYGON":4})
if __name__=="__main__":unittest.main()
