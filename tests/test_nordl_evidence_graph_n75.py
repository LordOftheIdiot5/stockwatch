import copy,json,sys,unittest
from datetime import date
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from nordl_evidence_graph_n75 import graph
class GraphTests(unittest.TestCase):
    def setUp(self):
        self.docs=[json.loads((ROOT/"data"/p).read_text()) for p in ("grid-evidence-registry-v1.json","grid-listing-expansion-v1.json","listing-coverage-v1.json")]
        self.day=max(date.fromisoformat(self.docs[0]["reviewed"]),date.fromisoformat(self.docs[1]["reviewed"]),date(2026,12,4))
    def build(self):return graph(*self.docs,self.day)
    def test_existing_evidence(self):
        g=self.build()
        self.assertEqual(g["summary"]["stories"],5)
        self.assertEqual(g["summary"]["linkedStories"],3)
        self.assertEqual(g["summary"]["unresolvedStories"],2)
        self.assertEqual(g["publication"],"review_candidate_only")
        self.assertEqual(g,self.build())
        self.assertTrue(all(x["source"].startswith("https://") for x in g["edges"]))
        self.assertFalse(any(x["to"] in ("NKT.CO","IFX.DE") for x in g["edges"]))
    def test_parent_not_event_issuer(self):
        g=self.build()
        self.assertTrue(any(x["from"]=="grid:hitachi-energy" and x["to"]=="grid:XTKS:6501" and x["kind"]=="documented_operating_subsidiary" for x in g["edges"]))
        self.assertFalse(any(x["from"]=="event:hitachi-ms" and x["to"]=="grid:XTKS:6501" for x in g["edges"]))
    def test_mismatched_exposure_rejected(self):
        next(x for x in self.docs[1]["records"] if x["id"]=="grid:XIST:ASTOR")["exposureSource"]="https://example.com/wrong"
        with self.assertRaises(ValueError):self.build()
    def test_wrong_parent_rejected(self):
        next(x for x in self.docs[0]["operatingEntities"] if x["id"]=="grid:hitachi-energy")["parentId"]="grid:XETR:ENR"
        with self.assertRaises(ValueError):self.build()
    def test_duplicate_identity_rejected(self):
        self.docs[1]["records"].append(copy.deepcopy(self.docs[1]["records"][0]))
        with self.assertRaises(ValueError):self.build()
    def test_future_registry_rejected(self):
        with self.assertRaises(ValueError):graph(*self.docs,date(2026,12,1))
    def test_no_price_fields(self):
        g=self.build()
        self.assertTrue(all(not ({"price","priceDate","priceStatus","quote"}&set(x)) for x in g["nodes"]))
if __name__=="__main__":unittest.main()
