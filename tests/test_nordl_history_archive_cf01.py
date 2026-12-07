import copy,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_history_archive_cf01 as m

class Reconciliation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.coverage=m.discover()
    def plan(self):
        rows={}
        for row in self.coverage:
            ident=row["dataset"]
            rows[ident]=["a"*64,ident,"","already_present",100,row["snapshotVerifiedRecords"],None,None,None,row["snapshotSha256"]]
        return {"run":[None,None,None,None,"2026-12-07T23:00:00+00:00"],"rows":list(rows.values())}
    def test_exact_snapshot_hashes_and_counts(self):
        result=m.reconcile(self.coverage,self.plan())
        self.assertEqual((result["status"],result["matchedSnapshots"],result["expectedSnapshots"]),("reconciled",11,11))
        self.assertFalse(result["freshIndividualObjectReadback"])
        self.assertFalse(result["publicPublication"])
        self.assertFalse(result["productionD1Written"])
    def test_hash_and_count_mismatch(self):
        plan=self.plan()
        plan["rows"][0][9]="b"*64
        plan["rows"][1][5]+=1
        result=m.reconcile(self.coverage,plan)
        self.assertEqual(result["matchedSnapshots"],9)
        self.assertEqual(result["status"],"incomplete")
        self.assertIn("snapshot_hash_mismatch",{x["status"] for x in result["datasets"]})
        self.assertIn("record_count_mismatch",{x["status"] for x in result["datasets"]})
    def test_missing_and_unverified(self):
        plan=self.plan()
        plan["rows"].pop()
        plan["rows"][0][3]="permission_pending"
        result=m.reconcile(self.coverage,plan)
        self.assertEqual(result["matchedSnapshots"],9)
        self.assertIn("not_in_current_receipt",{x["status"] for x in result["datasets"]})
        self.assertIn("not_verified_in_current_receipt",{x["status"] for x in result["datasets"]})
    def test_duplicate_receipt_rejected(self):
        plan=self.plan()
        plan["rows"].append(plan["rows"][0])
        with self.assertRaises(ValueError):m.reconcile(self.coverage,plan)
    def test_incomplete_or_conflicting_discovery_rejected(self):
        row=self.coverage[0]
        with self.assertRaises(ValueError):m.reconcile([x for x in self.coverage if x["dataset"]!=row["dataset"]],self.plan())
        changed=copy.deepcopy(row)
        changed["snapshotSha256"]="c"*64
        with self.assertRaises(ValueError):m.reconcile([*self.coverage,changed],self.plan())
if __name__=="__main__":unittest.main()
