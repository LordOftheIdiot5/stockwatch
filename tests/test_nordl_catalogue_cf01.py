import copy,json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_catalogue_cf01 as m
class Catalogue(unittest.TestCase):
    def setUp(self):self.doc=json.loads(m.REGISTRY.read_text())
    def test_five_projects_and_contracts(self):
        rows=m.discover(self.doc)
        self.assertEqual(len(rows),16)
        self.assertEqual({r["project"] for r in rows},set(m.PROJECTS))
        self.assertTrue(all(not r["publicPublication"] and r["liveAvailability"]=="not_established_by_registry" for r in rows))
    def test_topics_and_provenance(self):
        rows=m.discover(self.doc,"energy")
        self.assertEqual({r["project"] for r in rows},{"stockwatch","energy","leivro"})
        self.assertTrue(all("/blob/" in r["evidence"] for r in rows))
        self.assertEqual(len(m.discover(self.doc,project="crypto")),4)
        self.assertEqual(m.discover(self.doc,topic="unknown"),[])
    def test_invalid_scope_duplicate_and_path(self):
        for mutate in (lambda d:d.update(publicPublication=True),lambda d:d["projects"][0]["contracts"][0].update(path="../secret"),lambda d:d["projects"][0]["contracts"].append(copy.deepcopy(d["projects"][0]["contracts"][0])),lambda d:d["projects"][0]["contracts"][0].update(metrics={"total":100}),lambda d:d["projects"][0].update(revision="main")):
            doc=copy.deepcopy(self.doc);mutate(doc)
            with self.assertRaises(ValueError):m.check(doc)
    def test_shared_series_and_nonadditive_metrics(self):
        self.assertEqual(self.doc["sharedSeries"][0]["projects"],["stockwatch","energy"])
        rows=m.discover(self.doc,project="energy")
        self.assertEqual(next(r for r in rows if r["id"]=="monthly-archive")["metrics"],{"partitions":10,"partitionRows":5388})
if __name__=="__main__":unittest.main()
