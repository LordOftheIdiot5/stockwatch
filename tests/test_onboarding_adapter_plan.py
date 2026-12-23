import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from onboarding_adapter_plan import plan

class Routing(unittest.TestCase):
    def test_fail_closed(self):
        t=dict(id="t",company_id="c",capability="financials",status="due",company_status="enabled",next_eligible="2026-12-18")
        e=dict(capability="financials",source_id="fixture",adapter_id="sec-companyfacts",collection_allowed=1,retention_allowed=1)
        self.assertEqual(plan([t],[]),[])
        self.assertEqual(plan([t],[dict(e,retention_allowed=0)]),[])
        self.assertEqual(plan([t],[dict(e,adapter_id="unknown")]),[])
        self.assertEqual(plan([dict(t,company_status="paused")],[e]),[])
        self.assertEqual(plan([t],[e],as_of="2026-12-18")[0]["task_id"],"t")
        self.assertEqual(plan([t],[e],0),[])

    def test_receipts(self):
        from onboarding_adapter_plan import validate_receipt
        route=dict(task_id="t",company_id="c",adapter_id="sec-companyfacts")
        r=dict(route,run_id="run",status="completed",records=2,result_digest="a"*64,from_date="2025-01-01",through_date="2025-12-31")
        self.assertEqual(validate_receipt(route,r)["records"],2)
        for change in (dict(company_id="other"),dict(records=0),dict(result_digest="bad"),dict(from_date="2026-01-01"),dict(status="failed")):
            with self.assertRaises(ValueError): validate_receipt(route,dict(r,**change))

    def test_due_and_lease(self):
        t=dict(id="t",company_id="c",capability="financials",status="due",company_status="enabled",next_eligible="2026-12-18")
        e=dict(capability="financials",source_id="fixture",adapter_id="sec-companyfacts",collection_allowed=1,retention_allowed=1)
        self.assertEqual(plan([t],[e],as_of="2026-12-17"),[])
        self.assertEqual(plan([dict(t,lease_run="active")],[e],as_of="2026-12-18"),[])
        self.assertEqual(len(plan([t],[e],as_of="2026-12-18")),1)

    def test_atomic_claim(self):
        import sqlite3
        from onboarding_adapter_plan import claim_statement
        db=sqlite3.connect(":memory:")
        db.executescript("CREATE TABLE onboarding_tasks(id,company_id,capability,status,next_eligible,lease_run,lease_until,attempts,last_attempt); CREATE TABLE onboarding_companies(id,status); CREATE TABLE onboarding_entitlements(capability,source_id,adapter_id,collection_allowed,retention_allowed); INSERT INTO onboarding_tasks VALUES('t','c','financials','due','2026-12-18',NULL,NULL,0,NULL); INSERT INTO onboarding_companies VALUES('c','enabled');")
        r=dict(task_id="t",company_id="c",capability="financials",source_id="s",adapter_id="sec-companyfacts")
        sql,args=claim_statement(r,"run","2026-12-18T12:00:00+00:00","2026-12-18T12:30:00+00:00")
        self.assertEqual(db.execute(sql,args).rowcount,0)
        db.execute("INSERT INTO onboarding_entitlements VALUES('financials','s','sec-companyfacts',1,1)")
        self.assertEqual(db.execute(sql,args).rowcount,1)
        self.assertEqual(db.execute(sql,args).rowcount,0)
        self.assertEqual(db.execute("SELECT status,attempts FROM onboarding_tasks").fetchone(),("running",1))

    def test_completion_atomic(self):
        import sqlite3
        from onboarding_adapter_plan import completion_statements
        db=sqlite3.connect(":memory:")
        db.executescript("CREATE TABLE onboarding_tasks(id,company_id,capability,status,phase,next_eligible,lease_run,lease_until,last_success); CREATE TABLE onboarding_companies(id,status); CREATE TABLE onboarding_entitlements(capability,source_id,adapter_id,collection_allowed,retention_allowed); CREATE TABLE onboarding_receipts(run_id,task_id,collector,status,records,from_date,through_date,result_digest,at,PRIMARY KEY(run_id,task_id)); INSERT INTO onboarding_tasks VALUES('t','c','financials','running','backfill',NULL,'run','2026-12-18T13:00:00Z',NULL); INSERT INTO onboarding_companies VALUES('c','enabled'); INSERT INTO onboarding_entitlements VALUES('financials','s','sec-companyfacts',1,1);")
        route=dict(task_id="t",company_id="c",capability="financials",source_id="s",adapter_id="sec-companyfacts")
        r=dict(route,run_id="run",status="completed",records=2,result_digest="a"*64,from_date="2025-01-01",through_date="2025-12-31")
        batch=completion_statements(route,r,"2026-12-18T12:30:00Z")
        with db:
            for sql,args in batch: self.assertEqual(db.execute(sql,args).rowcount,1)
        self.assertEqual(db.execute("SELECT status,phase,next_eligible,lease_run FROM onboarding_tasks").fetchone(),("due","refresh","2026-12-25",None))
        with db:
            for sql,args in batch: self.assertEqual(db.execute(sql,args).rowcount,0)
        self.assertEqual(db.execute("SELECT count(*) FROM onboarding_receipts").fetchone()[0],1)

    def test_expired_lease_recovery(self):
        import sqlite3
        from onboarding_adapter_plan import recovery_statements
        db=sqlite3.connect(":memory:")
        db.executescript("CREATE TABLE onboarding_tasks(id,company_id,capability,status,next_eligible,lease_run,lease_until,reason); CREATE TABLE onboarding_companies(id,status); CREATE TABLE onboarding_entitlements(capability,collection_allowed,retention_allowed); INSERT INTO onboarding_tasks VALUES('t','c','financials','running',NULL,'run','2026-12-18T11:00:00Z',NULL); INSERT INTO onboarding_companies VALUES('c','enabled'); INSERT INTO onboarding_entitlements VALUES('financials',1,1);")
        for sql,args in recovery_statements("2026-12-18T12:00:00Z"): db.execute(sql,args)
        self.assertEqual(db.execute("SELECT status,next_eligible,lease_run FROM onboarding_tasks").fetchone(),("retry_wait","2026-12-19",None))
        for sql,args in recovery_statements("2026-12-19T12:00:00Z"): db.execute(sql,args)
        self.assertEqual(db.execute("SELECT status FROM onboarding_tasks").fetchone()[0],"due")
