import pathlib,sys,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from statistical_archive_n85 import snapshots,archive,verify
class Test(unittest.TestCase):
 def test_actual_snapshots(self):
    a=list(snapshots(ROOT))
    self.assertEqual(len(a),14)
    self.assertEqual(sum(x[1] for x in a[:6]),20862)
    self.assertEqual(a[-1][1],2125)
    self.assertEqual(sum(x[1] for x in a[6:8]),13326)
    self.assertEqual(sum(x[1] for x in a[8:10]),4459)
 def test_immutable_keys(self):
    calls=[]
    def put(client,raw,key,metadata,kind):
        calls.append(key);return "stored"
    a=archive(None,ROOT,put);b=archive(None,ROOT,put)
    self.assertEqual(a,b);self.assertEqual(calls[:14],calls[14:])
    self.assertTrue(all(x["readbackVerified"] for x in a))
 def test_unreviewed(self):
    with self.assertRaises(ValueError):verify("signals.json",{"schemaVersion":1})
if __name__=="__main__":unittest.main()
