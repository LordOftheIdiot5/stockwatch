import sys,unittest,sqlite3
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import d1_archive_canary_cf01 as m
from test_archive_run_receipt_cf01 import Receipt,NOW
import archive_run_receipt_cf01 as receipts
ENV={"GITHUB_REF":"refs/heads/main","GITHUB_EVENT_NAME":"push","CLOUDFLARE_ACCOUNT_ID":"a"*32,"CLOUDFLARE_D1_READ_TOKEN":"read","CLOUDFLARE_D1_WRITE_TOKEN":"write"}
IDENT="00000000-0000-0000-0000-000000000001"
def inventory(account,token):
    assert token=="read"
    return {"success":True,"result":[{"name":m.PROPOSED,"uuid":IDENT},{"name":"other","uuid":"00000000-0000-0000-0000-000000000002"}],"result_info":{"count":2,"page":1,"total_count":2}}
class Fake:
    def __init__(self):
        self.db=sqlite3.connect(":memory:");self.db.row_factory=sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON");self.writes=0
    def __call__(self,account,ident,token,body=None):
        assert ident==IDENT
        if body is None:
            assert token=="write";return {"uuid":IDENT,"name":m.PROPOSED}
        out=[]
        with self.db:
            for query in body["batch"]:
                sql=query["sql"]
                if not sql.startswith("SELECT"):
                    assert token=="write";self.writes+=1
                else:assert token=="read"
                cur=self.db.execute(sql,query.get("params",[]))
                out.append({"success":True,"results":[dict(r) for r in cur.fetchall()]})
        return out
class Canary(unittest.TestCase):
    def plan(self):
        a,b=Receipt().fixtures()
        doc=receipts.build(a,b,"123","1","b"*40,NOW)
        return m.plan_from_receipt(receipts.pointer_for(doc)["receiptKey"],receipts.payload(doc))
    def test_exact_target_migration_index_and_replay(self):
        fake=Fake();plan=self.plan()
        one=m.migrate_and_index(ENV,plan,inventory,fake)
        self.assertTrue(one["schemaCreated"]);self.assertEqual(one["indexedDatasetRows"],26)
        self.assertEqual(one["verifiedObjects"],25)
        self.assertTrue(one["receiptReadbackVerified"]);self.assertEqual(fake.writes,6)
        two=m.migrate_and_index(ENV,plan,inventory,fake)
        self.assertTrue(two["receiptPreviouslyIndexed"]);self.assertFalse(two["productionD1Written"])
        self.assertEqual(fake.writes,6)
    def test_unknown_schema_or_conflict_never_overwritten(self):
        fake=Fake();fake.db.execute("CREATE TABLE unrelated(a)")
        with self.assertRaises(ValueError):m.migrate_and_index(ENV,self.plan(),inventory,fake)
        self.assertEqual(fake.writes,0)
        fake=Fake();plan=self.plan()
        m.migrate_and_index(ENV,plan,inventory,fake)
        fake.db.execute(f"UPDATE {m.DATA} SET verified_bytes=99 WHERE dataset='housing-n77'")
        with self.assertRaises(ValueError):m.migrate_and_index(ENV,plan,inventory,fake)
        self.assertEqual(fake.writes,6)
    def test_missing_target_and_wrong_identity_block_before_sql(self):
        def absent(*args):
            x=inventory(*args);x["result"][0]["name"]="wrong";return x
        fake=Fake()
        with self.assertRaises(ValueError):m.resolve(ENV,absent,fake)
        def wrong(*a):return {"name":"wrong","uuid":IDENT}
        with self.assertRaises(ValueError):m.resolve(ENV,inventory,wrong)
        for env in ({**ENV,"GITHUB_REF":"refs/heads/feature"},{**ENV,"CLOUDFLARE_D1_WRITE_TOKEN":""}):
            with self.assertRaises(ValueError):m.resolve(env,lambda *a:self.fail("unexpected contact"),fake)
    def test_incremental_only_existing_schema_and_exact_current_run(self):
        plan=self.plan()
        env={**ENV,"GITHUB_EVENT_NAME":"schedule","GITHUB_RUN_ID":"123","GITHUB_RUN_ATTEMPT":"1","ARCHIVE_REVISION":"b"*40}
        fake=Fake()
        with self.assertRaisesRegex(ValueError,"existing accepted schema"):m.migrate_and_index(env,plan,inventory,fake,incremental=True)
        self.assertEqual(fake.writes,0)
        m.migrate_and_index(ENV,plan,inventory,fake)
        replay=m.migrate_and_index(env,plan,inventory,fake,incremental=True)
        self.assertFalse(replay["productionD1Written"])
        self.assertEqual(fake.writes,6)
        for key,bad in (("GITHUB_RUN_ID","124"),("GITHUB_RUN_ATTEMPT","2"),("ARCHIVE_REVISION","a"*40)):
            with self.assertRaisesRegex(ValueError,"does not belong"):m.migrate_and_index({**env,key:bad},plan,lambda *a:self.fail("no contact"),fake,incremental=True)
        a,b=Receipt().fixtures()
        doc=receipts.build(a,b,"124","1","b"*40,NOW)
        new=m.plan_from_receipt(receipts.pointer_for(doc)["receiptKey"],receipts.payload(doc))
        result=m.migrate_and_index({**env,"GITHUB_RUN_ID":"124"},new,inventory,fake,incremental=True)
        self.assertFalse(result["schemaCreated"]);self.assertTrue(result["productionD1Written"])
        self.assertEqual(fake.writes,8)
        self.assertEqual(fake.db.execute(f"SELECT count(*) FROM {m.RUN}").fetchone()[0],2)
        self.assertEqual(fake.db.execute(f"SELECT count(*) FROM {m.DATA}").fetchone()[0],52)
        with self.assertRaises(ValueError):m.migrate_and_index(env,plan,inventory,fake)
if __name__=="__main__":unittest.main()
