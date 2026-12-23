"""Offline routing plan. No network, task claims, entitlement grants or writes."""

ROUTES = {
    "sec-companyfacts": ("financials", "scan.yml", "scripts/sec_companyfacts.py"),
    "sec-public-fundamentals": ("financials", "scan.yml", "scripts/sec_public_fundamentals.py"),
    "esef-bulk": ("financials", "esef-bulk-fundamentals.yml", "scripts/esef_bulk_fundamentals.py"),
    "relationship-discovery": ("contracts_capacity", "scan.yml", "scripts/relationship_discovery.py"),
}

def plan(tasks, entitlements, limit=25, as_of=None):
    from datetime import date
    as_of = date.fromisoformat(as_of) if as_of else date.today()
    if not isinstance(limit, int) or not 0 <= limit <= 25:
        raise ValueError("invalid batch limit")
    grants = {e["capability"]: e for e in entitlements}
    result = []
    for task in sorted(tasks, key=lambda t: (t.get("next_eligible") or "", t["id"])):
        if len(result) >= limit:
            break
        if task.get("status") != "due" or task.get("company_status") != "enabled":
            continue
        due = task.get("next_eligible")
        if not due or date.fromisoformat(due) > as_of or task.get("lease_run") or task.get("lease_until"):
            continue
        grant = grants.get(task["capability"], {})
        route = ROUTES.get(grant.get("adapter_id"))
        if not route or route[0] != task["capability"] or not grant.get("source_id") or grant.get("collection_allowed") != 1 or grant.get("retention_allowed") != 1:
            continue
        result.append(dict(task_id=task["id"], company_id=task["company_id"], capability=task["capability"], source_id=grant["source_id"], adapter_id=grant["adapter_id"], workflow=route[1], script=route[2]))
    return result


def validate_receipt(route, receipt):
    """Validate a company-specific result; never infer success from workflow exit."""
    import re
    from datetime import date
    if any(receipt.get(k) != route.get(k) for k in ("task_id", "company_id", "adapter_id")):
        raise ValueError("receipt identity mismatch")
    if not receipt.get("run_id") or receipt.get("status") not in ("completed", "failed", "no_change"):
        raise ValueError("invalid receipt status")
    n = receipt.get("records")
    if type(n) is not int or n < 0:
        raise ValueError("invalid record count")
    if receipt["status"] == "completed" and n == 0:
        raise ValueError("completion requires evidence")
    if receipt["status"] == "failed" and n != 0:
        raise ValueError("failed receipt cannot claim records")
    if receipt["status"] != "failed":
        if not re.fullmatch(r"[0-9a-f]{64}", receipt.get("result_digest") or ""):
            raise ValueError("missing result digest")
        start, end = date.fromisoformat(receipt["from_date"]), date.fromisoformat(receipt["through_date"])
        if start > end:
            raise ValueError("reversed coverage dates")
    return {k: receipt.get(k) for k in ("run_id", "task_id", "status", "records", "from_date", "through_date", "result_digest")} | {"collector": route["adapter_id"]}


CLAIM_SQL = """UPDATE onboarding_tasks SET status='running', lease_run=?, lease_until=?,
    attempts=attempts+1, last_attempt=?
    WHERE id=? AND company_id=? AND capability=? AND status='due'
      AND next_eligible<=? AND lease_run IS NULL AND lease_until IS NULL
      AND EXISTS (SELECT 1 FROM onboarding_companies c WHERE c.id=onboarding_tasks.company_id AND c.status='enabled')
      AND EXISTS (SELECT 1 FROM onboarding_entitlements e WHERE e.capability=onboarding_tasks.capability
        AND e.source_id=? AND e.adapter_id=? AND e.collection_allowed=1 AND e.retention_allowed=1)"""

def claim_statement(route, run_id, now, lease_until):
    from datetime import datetime, timezone, timedelta
    start, end = datetime.fromisoformat(now), datetime.fromisoformat(lease_until)
    if not run_id or start.utcoffset() != timedelta(0) or end.utcoffset() != timedelta(0) or not timedelta(0) < end-start <= timedelta(hours=1):
        raise ValueError("invalid lease")
    return CLAIM_SQL, (run_id, lease_until, now, route["task_id"], route["company_id"], route["capability"], start.date().isoformat(), route["source_id"], route["adapter_id"])


def completion_statements(route, receipt, now):
    """Execute both statements in one atomic batch; stale leases write nothing."""
    from datetime import datetime, timedelta
    r=validate_receipt(route,receipt)
    at=datetime.fromisoformat(now)
    if at.utcoffset()!=timedelta(0): raise ValueError("UTC required")
    guard="""id=? AND status='running' AND lease_run=? AND julianday(lease_until)>julianday(?)
      AND EXISTS (SELECT 1 FROM onboarding_companies c WHERE c.id=onboarding_tasks.company_id AND c.status='enabled')
      AND EXISTS (SELECT 1 FROM onboarding_entitlements e WHERE e.capability=onboarding_tasks.capability AND e.source_id=? AND e.adapter_id=? AND e.collection_allowed=1 AND e.retention_allowed=1)"""
    args=(r['task_id'],r['run_id'],now,route['source_id'],route['adapter_id'])
    insert="INSERT INTO onboarding_receipts(run_id,task_id,collector,status,records,from_date,through_date,result_digest,at) SELECT ?,?,?,?,?,?,?,?,? FROM onboarding_tasks WHERE "+guard
    failed=r['status']=='failed'
    cadence={'financials':7,'contracts_capacity':7}[route['capability']]
    next_day=(at.date()+timedelta(days=1 if failed else cadence)).isoformat()
    update="UPDATE onboarding_tasks SET status=?, phase=CASE WHEN ? THEN phase ELSE 'refresh' END, next_eligible=?, last_success=CASE WHEN ? THEN last_success ELSE ? END, lease_run=NULL,lease_until=NULL WHERE "+guard+" AND EXISTS (SELECT 1 FROM onboarding_receipts r WHERE r.run_id=? AND r.task_id=onboarding_tasks.id)"
    return [(insert,tuple(r[k] for k in ('run_id','task_id','collector','status','records','from_date','through_date','result_digest'))+(now,)+args),(update,('retry_wait' if failed else 'due',failed,next_day,failed,now)+args+(r['run_id'],))]


def recovery_statements(now):
    """Recover expired leases and promote eligible retries; run atomically."""
    from datetime import datetime, timedelta
    at=datetime.fromisoformat(now)
    if at.utcoffset()!=timedelta(0): raise ValueError("UTC required")
    eligible="""EXISTS (SELECT 1 FROM onboarding_companies c WHERE c.id=onboarding_tasks.company_id AND c.status='enabled') AND EXISTS (SELECT 1 FROM onboarding_entitlements e WHERE e.capability=onboarding_tasks.capability AND e.collection_allowed=1 AND e.retention_allowed=1)"""
    tomorrow=(at.date()+timedelta(days=1)).isoformat()
    return [("UPDATE onboarding_tasks SET status='retry_wait',next_eligible=?,lease_run=NULL,lease_until=NULL,reason='expired execution lease' WHERE status='running' AND julianday(lease_until)<=julianday(?) AND "+eligible,(tomorrow,now)),("UPDATE onboarding_tasks SET status='due',reason='retry eligible' WHERE status='retry_wait' AND next_eligible<=? AND lease_run IS NULL AND lease_until IS NULL AND "+eligible,(at.date().isoformat(),))]
