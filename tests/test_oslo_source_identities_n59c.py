import json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from oslo_source_identities_n59c import project,daily_queue
class Oslo(unittest.TestCase):
    def setUp(self):
        self.base=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
        self.doc=json.loads((ROOT/"data/oslo-source-identities-n59c.json").read_text())
    def test_actual_identity_overlay(self):
        rows=project(self.base,self.doc)
        self.assertEqual([r["id"] for r in rows],[r["id"] for r in self.base])
        changed=[r for r in rows if r.get("sourceIdentity")]
        from collections import Counter
        self.assertEqual(Counter(r["mic"] for r in changed),{"MERK":5,"XOAS":1,"XOSL":2})
        self.assertTrue(all(r["priceDate"] is None for r in changed))
        queue=json.loads((ROOT/"data/price-source-queue-v1.json").read_text())
        result=daily_queue(queue,rows)
        ids={r["id"]:r for r in result["queues"]["euronext"]["records"]}
        for r in changed:
            if r["mic"]=="XOSL":
                self.assertEqual(ids[r["id"]]["isin"],r["isin"])
                self.assertEqual(ids[r["id"]]["identityStatus"],"isin_and_mic")
            else:self.assertNotIn(r["id"],ids)
    def test_conflicts(self):
        for field,value in (("registryName","different"),("isin","NO0000000000"),("mic","XNAS")):
            import copy
            d=copy.deepcopy(self.doc);d["records"][0][field]=value
            with self.assertRaises(ValueError):project(self.base,d)
if __name__=="__main__":unittest.main()
