import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import d1_archive_health_cf01 as m
import d1_archive_canary_cf01 as canary
from test_d1_archive_canary_cf01 import Fake,Canary,ENV,IDENT,inventory
from test_archive_run_receipt_cf01 import Receipt,NOW
import archive_run_receipt_cf01 as receipts

class ReadOnly:
    def __init__(self,fake):self.fake=fake;self.calls=0
    def __call__(self,account,ident,token,body=None):
        assert ident==IDENT and token=="read"
        self.calls+=1
        if body is None:return {"name":m.PROPOSED,"uuid":IDENT,"file_size":65536}
        assert all(x["sql"].startswith("SELECT ") for x in body["batch"])
        return self.fake(account,ident,token,body)
class Health(unittest.TestCase):
    def setUp(self):
        self.plan=Canary().plan();self.fake=Fake()
        canary.migrate_and_index(ENV,self.plan,inventory,self.fake)
        self.read=ReadOnly(self.fake)
        self.env={k:v for k,v in ENV.items() if k!="CLOUDFLARE_D1_WRITE_TOKEN"}
    def test_exact_current_and_bounded_history(self):
        out=m.health(self.env,self.plan,inventory,self.read)
        self.assertEqual(out["status"],"healthy");self.assertEqual(out["recentIndexedRuns"],1)
        self.assertEqual(out["databaseFileBytes"],65536);self.assertEqual(out["currentReceiptDatasetRows"],26)
        self.assertFalse(out["accountUsageVerified"]);self.assertFalse(out["productionD1Written"])
        self.assertEqual(self.fake.writes,6)
    def test_lag_and_corruption_distinguished(self):
        a,b=Receipt().fixtures()
        doc=receipts.build(a,b,"124","1","b"*40,NOW)
        new=canary.plan_from_receipt(receipts.pointer_for(doc)["receiptKey"],receipts.payload(doc))
        self.assertEqual(m.health(self.env,new,inventory,self.read)["status"],"index_lag")
        self.fake.db.execute(f"UPDATE {m.DATA} SET verified_bytes=99 WHERE dataset='housing-n77'")
        with self.assertRaises(ValueError):m.health(self.env,self.plan,inventory,self.read)
        self.assertEqual(self.fake.writes,6)
    def test_exact_expanded_and_source_checked_read_only(self):
        root=Path(__file__).resolve().parents[1]
        for path in ("port-throughput-d1-fixture.sql","port-source-schema-migration.review.sql"):
            self.fake.db.executescript((root/"deploy/cloudflare-migration"/path).read_text(encoding="utf-8"))
            out=m.health(self.env,self.plan,inventory,self.read)
            self.assertEqual(out["status"],"healthy")
            self.assertTrue(out["schemaVerified"])
            self.assertFalse(out["productionD1Written"])
            self.assertEqual(self.fake.writes,6)
        self.fake.db.execute("DROP TABLE nordl_port_check_attempts_v1")
        with self.assertRaises(ValueError):m.health(self.env,self.plan,inventory,self.read)
        self.fake.db.execute("CREATE TABLE nordl_port_check_attempts_v1(scheduled_at TEXT PRIMARY KEY)")
        with self.assertRaises(ValueError):m.health(self.env,self.plan,inventory,self.read)
        self.assertEqual(self.fake.writes,6)
    def test_unknown_ref_and_schema(self):
        with self.assertRaises(ValueError):m.resolve_read({**self.env,"GITHUB_REF":"refs/heads/feature"},lambda *a:self.fail("contact"),self.read)
        self.fake.db.execute("CREATE TABLE unrelated(a)")
        with self.assertRaises(ValueError):m.health(self.env,self.plan,inventory,self.read)
        self.assertEqual(self.fake.writes,6)
if __name__=="__main__":unittest.main()
