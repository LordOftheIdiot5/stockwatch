// D1 storage for company onboarding (tables in database/0005 + 0006).
// Registry changes are one atomic D1 batch guarded by the expected generation AND this request's
// transaction ID, so a stale or concurrent request writes nothing (A02 "stale transaction witness").
// A repeated transaction ID returns the original result (idempotent operator retry).
import { nameKey, CADENCE_DAYS, addDays, digest, planTasks } from './identity.js';

export class Conflict extends Error { constructor(code, detail) { super(code); this.code = code; this.detail = detail; } }

const iso = now => new Date(now).toISOString();
const day = now => iso(now).slice(0, 10);
const COMPANY_COLS = 'id,kind,name,entity_id AS entityId,security_id AS securityId,mic,symbol,isin,country,registration_number AS registrationNumber,sector,venue,source_url AS sourceUrl,status,admitted_generation AS admittedGeneration,admitted_by AS admittedBy,admitted_at AS admittedAt,enabled_by AS enabledBy,enabled_at AS enabledAt,updated_at AS updatedAt';
const ENTITLED = `SELECT capability FROM onboarding_entitlements WHERE collection_allowed=1 AND retention_allowed=1`;

export async function readState(db) {
  const s = await db.prepare('SELECT generation,last_transaction AS lastTransaction,registry_digest AS registryDigest,baseline_digest AS baselineDigest,updated_at AS updatedAt FROM onboarding_state WHERE singleton=1').first();
  if (!s) throw new Conflict('not_initialised', 'apply database/0005 and 0006 first');
  const n = await db.prepare(`SELECT (SELECT count(*) FROM onboarding_baseline) AS baseline,
    (SELECT count(*) FROM onboarding_companies) AS companies,
    (SELECT count(*) FROM onboarding_companies WHERE status='enabled') AS enabled,
    (SELECT count(*) FROM onboarding_tasks WHERE status IN ('due','retry_wait','running')) AS activeTasks,
    (SELECT count(*) FROM onboarding_tasks WHERE status='await_entitlement') AS waitingTasks`).first();
  return { ...s, counts: n };
}

async function audited(db, transactionId) {
  return db.prepare('SELECT action,subject,actor,generation,at FROM onboarding_audit WHERE transaction_id=?').bind(transactionId).first();
}

// This version can only attest the reviewed pair. The existing audit row commits
// the exact content hash and generation. Never change the rows under an old hash.
const revisionRows = [
  {id:'EIOF.OL', mic:'XOSL', name:'Eidesvik Offshore ASA', isin:'NO0010263023', sector:'Shipping & offshore'},
  {id:'ELLOS.ST', mic:'XSTO', name:'Ellos Holding AB', isin:'SE0028799429', sector:'Retail'},
];
const revisionSubject = async () => 'EIOF-ELLOS-1/' + await digest(revisionRows);

export async function listingRevision(db) {
  const rows = (await db.prepare("SELECT generation,subject FROM onboarding_audit WHERE action='listing_revision'").all()).results;
  if (!rows.length) return null;
  if (rows.length !== 1 || rows[0].subject !== await revisionSubject())
    throw new Conflict('unknown_listing_revision');
  return {id:'EIOF-ELLOS-1', generation:rows[0].generation, rows:revisionRows};
}

export async function reviseListings(db, {actor, transactionId, expectedGeneration, requestDigest, now=Date.now()}) {
  const subject = await revisionSubject();
  const replay = await precheck(db,transactionId,expectedGeneration);
  if (replay) {
    if (replay.action !== 'listing_revision' || replay.subject !== subject || replay.actor !== actor ||
        replay.generation !== expectedGeneration+1) throw new Conflict('transaction_reused');
    return {replayed:true,generation:replay.generation};
  }
  const state = await readState(db);
  if (await listingRevision(db)) throw new Conflict('already_revised');
  const original = await db.prepare(`SELECT count(*) AS n FROM onboarding_baseline WHERE isin IS NULL AND
    ((id='EIOF.OL' AND name='Eiendomsspar' AND sector='Property' AND mic='XOSL' AND symbol_key='EIOF') OR
     (id='ELLOS.ST' AND name='Ellos' AND sector='Retail' AND mic='XSTO' AND symbol_key='ELLOS'))`).first();
  const collision = await db.prepare(`SELECT id FROM onboarding_baseline WHERE isin IN (?,?)
    UNION ALL SELECT id FROM onboarding_companies WHERE isin IN (?,?) OR
    (mic='XOSL' AND symbol_key='EIOF') OR (mic='XSTO' AND symbol_key='ELLOS') LIMIT 1`)
    .bind(...revisionRows.map(r=>r.isin), ...revisionRows.map(r=>r.isin)).first();
  if (original.n !== 2 || collision || state.counts.baseline !== 521 ||
      state.baselineDigest !== '21bc713b4bf765099a07b5d454a812b05a587894085c8d79af9679c67b92d3f3')
    throw new Conflict('listing_revision_mismatch');
  const generation = await commit(db,{expectedGeneration,transactionId,newDigest:state.registryDigest,
    now,action:'listing_revision',subject,actor,requestDigest},[]);
  return {replayed:false,generation};
}

// Hard conflicts block admission; name matches must be confirmed explicitly by the admin.
export async function duplicates(db, c) {
  const hard = [];
  const add = (rows, why) => { for (const r of rows.results || []) hard.push({ id: r.id, name: r.name, reason: why }); };
  if (c.mic) {
    add(await db.prepare('SELECT id,name FROM onboarding_baseline WHERE mic=? AND symbol_key=?').bind(c.mic, c.symbolKey).all(), 'same exchange and ticker in the 521 baseline');
    add(await db.prepare('SELECT id,name FROM onboarding_companies WHERE mic=? AND symbol_key=?').bind(c.mic, c.symbolKey).all(), 'same exchange and ticker already added');
  }
  if (c.isin) {
    add(await db.prepare('SELECT id,name FROM onboarding_baseline WHERE isin=?').bind(c.isin).all(), 'same ISIN in the 521 baseline');
    add(await db.prepare('SELECT id,name FROM onboarding_companies WHERE isin=?').bind(c.isin).all(), 'same ISIN already added');
  }
  add(await db.prepare('SELECT id,name FROM onboarding_companies WHERE id=? OR (kind=\'unlisted\' AND entity_id=?)').bind(c.id, c.entityId).all(), 'same company identity already added');
  const names = [
    ...((await db.prepare('SELECT id,name FROM onboarding_baseline WHERE name_key=?').bind(c.nameKey).all()).results || []),
    ...((await db.prepare('SELECT id,name FROM onboarding_companies WHERE name_key=?').bind(c.nameKey).all()).results || []),
  ];
  const revision = await listingRevision(db);
  for (const row of revision?.rows || []) {
    for (const h of hard) if (h.id === row.id) h.name = row.name;
    if (row.isin === c.isin) hard.push({id:row.id, name:row.name, reason:'same ISIN in reviewed revision'});
    const i = names.findIndex(n=>n.id === row.id);
    if (i>=0) names.splice(i,1);
    if (nameKey(row.name) === c.nameKey) names.push(row);
  }
  const seen = new Set();
  return { hard: hard.filter(h => !seen.has(h.id + h.reason) && seen.add(h.id + h.reason)), nameMatches: names.map(r => ({ id: r.id, name: r.name })) };
}

async function registryDigest(db, change) {
  const rows = (await db.prepare('SELECT id,status FROM onboarding_companies ORDER BY id').all()).results || [];
  const map = new Map(rows.map(r => [r.id, r.status]));
  if (change) map.set(change.id, change.status);
  return digest([...map.entries()].sort((a, b) => a[0].localeCompare(b[0])));
}

// Runs statements as one batch that only takes effect if this transaction wins the generation.
async function commit(db, { expectedGeneration, transactionId, newDigest, now, action, subject, actor, requestDigest }, statements) {
  const guard = `(SELECT last_transaction FROM onboarding_state WHERE singleton=1)=?`;
  const batch = [
    db.prepare('UPDATE onboarding_state SET generation=generation+1,last_transaction=?,registry_digest=?,updated_at=? WHERE singleton=1 AND generation=?')
      .bind(transactionId, newDigest, iso(now), expectedGeneration),
    ...statements.map(([sql, args]) => db.prepare(sql.replace('/*GUARD*/', guard)).bind(...args, transactionId)),
    db.prepare(`INSERT INTO onboarding_audit (transaction_id,action,subject,actor,generation,request_digest,at)
      SELECT ?,?,?,?,generation,?,? FROM onboarding_state WHERE singleton=1 AND last_transaction=?`)
      .bind(transactionId, action, subject, actor, requestDigest, iso(now), transactionId),
  ];
  await db.batch(batch);
  const s = await db.prepare('SELECT generation,last_transaction AS lastTransaction FROM onboarding_state WHERE singleton=1').first();
  if (s.lastTransaction !== transactionId || s.generation !== expectedGeneration + 1) throw new Conflict('stale_generation', { current: s.generation });
  return s.generation;
}

async function precheck(db, transactionId, expectedGeneration) {
  const prior = await audited(db, transactionId);
  if (prior) return { replayed: true, ...prior };
  const s = await readState(db);
  if (s.generation !== expectedGeneration) throw new Conflict('stale_generation', { current: s.generation });
  return null;
}

const activateSql = (companyFilter, args) => [`UPDATE onboarding_tasks SET status='due', next_eligible=?, reason='ready for the approved source'
  WHERE status='await_entitlement' AND capability IN (${ENTITLED}) AND company_id IN (SELECT id FROM onboarding_companies WHERE status='enabled' ${companyFilter})
  AND /*GUARD*/`, args];

export async function admit(db, company, { actor, transactionId, expectedGeneration, confirmNameMatches = [], enable = false, now = Date.now(), requestDigest }) {
  const replay = await precheck(db, transactionId, expectedGeneration);
  if (replay) return replay;
  const dup = await duplicates(db, company);
  if (dup.hard.length) throw new Conflict('duplicate', dup);
  const found = dup.nameMatches.map(m => m.id).sort(), confirmed = [...new Set(confirmNameMatches)].sort();
  if (JSON.stringify(found) !== JSON.stringify(confirmed)) throw new Conflict('confirm_name_matches', dup);
  const status = enable ? 'enabled' : 'admitted', at = iso(now);
  const newDigest = await registryDigest(db, { id: company.id, status });
  const stmts = [[`INSERT INTO onboarding_companies (id,kind,name,name_key,entity_id,security_id,mic,symbol,symbol_key,isin,country,registration_number,sector,venue,source_url,status,admitted_generation,admitted_by,admitted_at,enabled_by,enabled_at,updated_at)
    SELECT ?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,generation,?,?,?,?,? FROM onboarding_state WHERE singleton=1 AND /*GUARD*/`,
    [company.id, company.kind, company.name, company.nameKey, company.entityId, company.securityId, company.mic, company.symbol, company.symbolKey,
      company.isin, company.country, company.registrationNumber, company.sector, company.venue, company.sourceUrl, status, actor, at,
      enable ? actor : null, enable ? at : null, at]]];
  for (const t of planTasks(company)) {
    stmts.push([`INSERT INTO onboarding_tasks (id,company_id,capability,scope,phase,status,reason) SELECT ?,?,?,?,?,?,? WHERE /*GUARD*/`,
      [await digest([company.id, t.capability]), company.id, t.capability, t.scope, t.phase, t.status, t.reason]]);
  }
  if (enable) stmts.push(activateSql('AND id=?', [day(now), company.id]));
  const generation = await commit(db, { expectedGeneration, transactionId, newDigest, now, action: enable ? 'add_and_enable' : 'add', subject: company.id, actor, requestDigest }, stmts);
  return { replayed: false, generation, id: company.id, status };
}

export async function setStatus(db, id, status, { actor, transactionId, expectedGeneration, now = Date.now(), requestDigest }) {
  if (!['enabled', 'paused'].includes(status)) throw new Conflict('invalid_status');
  const replay = await precheck(db, transactionId, expectedGeneration);
  if (replay) return replay;
  const row = await db.prepare('SELECT status FROM onboarding_companies WHERE id=?').bind(id).first();
  if (!row) throw new Conflict('not_found');
  if (row.status === status) throw new Conflict('unchanged');
  const at = iso(now), newDigest = await registryDigest(db, { id, status });
  const stmts = [[`UPDATE onboarding_companies SET status=?, updated_at=?, enabled_by=CASE WHEN ?='enabled' THEN ? ELSE enabled_by END,
    enabled_at=CASE WHEN ?='enabled' THEN ? ELSE enabled_at END WHERE id=? AND /*GUARD*/`, [status, at, status, actor, status, at, id]]];
  if (status === 'enabled') stmts.push(activateSql('AND id=?', [day(now), id]));
  const generation = await commit(db, { expectedGeneration, transactionId, newDigest, now, action: status === 'enabled' ? 'enable' : 'pause', subject: id, actor, requestDigest }, stmts);
  return { replayed: false, generation, id, status };
}

// Owner approval of a source for one capability (or withdrawal). Activates waiting tasks of enabled companies.
export async function setEntitlement(db, capability, grant, { actor, transactionId, expectedGeneration, now = Date.now(), requestDigest }) {
  const replay = await precheck(db, transactionId, expectedGeneration);
  if (replay) return replay;
  const s = await readState(db), at = iso(now);
  const stmts = [];
  if (grant) {
    stmts.push([`INSERT INTO onboarding_entitlements (capability,source_id,adapter_id,collection_allowed,retention_allowed,approved_by,approved_at,note)
      SELECT ?,?,?,1,1,?,?,? WHERE /*GUARD*/ ON CONFLICT(capability) DO UPDATE SET source_id=excluded.source_id,adapter_id=excluded.adapter_id,
      collection_allowed=1,retention_allowed=1,approved_by=excluded.approved_by,approved_at=excluded.approved_at,note=excluded.note`,
      [capability, grant.sourceId, grant.adapterId, actor, at, grant.note || null]]);
    stmts.push(activateSql('', [day(now)]));
  } else {
    stmts.push(['DELETE FROM onboarding_entitlements WHERE capability=? AND /*GUARD*/', [capability]]);
    stmts.push([`UPDATE onboarding_tasks SET status='await_entitlement', reason='source approval withdrawn', lease_run=NULL, lease_until=NULL
      WHERE capability=? AND status IN ('due','retry_wait','running') AND /*GUARD*/`, [capability]]);
  }
  const generation = await commit(db, { expectedGeneration, transactionId, newDigest: s.registryDigest, now,
    action: grant ? 'approve_source' : 'withdraw_source', subject: capability, actor, requestDigest }, stmts);
  return { replayed: false, generation, capability, approved: !!grant };
}

export async function listCompanies(db, { q = '', limit = 200, offset = 0 } = {}) {
  const term = '%' + String(q).toUpperCase().slice(0, 80) + '%';
  const companies = (await db.prepare(`SELECT ${COMPANY_COLS} FROM onboarding_companies WHERE name_key LIKE ? OR id LIKE ? ORDER BY admitted_at DESC,id LIMIT ? OFFSET ?`)
    .bind(term, term, Math.min(500, limit),offset).all()).results || [];
  const tasks = (await db.prepare(`SELECT company_id AS companyId,capability,phase,status,attempts,last_success AS lastSuccess,next_eligible AS nextEligible,reason FROM onboarding_tasks
    WHERE company_id IN (SELECT id FROM onboarding_companies WHERE name_key LIKE ? OR id LIKE ? ORDER BY admitted_at DESC,id LIMIT ? OFFSET ?)`)
    .bind(term,term,Math.min(500,limit),offset).all()).results || [];
  const byCompany = new Map();
  for (const t of tasks) { if (!byCompany.has(t.companyId)) byCompany.set(t.companyId, []); byCompany.get(t.companyId).push(t); }
  return companies.map(c => ({ ...c, tasks: byCompany.get(c.id) || [] }));
}

export async function listEntitlements(db) {
  return (await db.prepare('SELECT capability,source_id AS sourceId,adapter_id AS adapterId,approved_by AS approvedBy,approved_at AS approvedAt,note FROM onboarding_entitlements ORDER BY capability').all()).results || [];
}

export async function recentAudit(db, limit = 30) {
  return (await db.prepare('SELECT seq,action,subject,actor,generation,at FROM onboarding_audit ORDER BY seq DESC LIMIT ?').bind(limit).all()).results || [];
}

export async function sectors(db) {
  return ((await db.prepare(`SELECT sector FROM onboarding_baseline WHERE sector IS NOT NULL AND sector<>'' UNION SELECT sector FROM onboarding_companies ORDER BY 1`).all()).results || []).map(r => r.sector);
}

// ---- Collector side (existing GitHub collectors call these with COLLECTOR_TOKEN) ----

const LEASE_MS = 30 * 60 * 1000;

export async function dueWork(db, capability, { now = Date.now(), limit = 50 } = {}) {
  const rows = (await db.prepare(`SELECT t.id AS taskId,t.capability,t.phase,t.status,t.attempts,t.last_success AS lastSuccess,t.watermark,
      c.id AS companyId,c.kind,c.name,c.mic,c.symbol,c.isin,c.country,c.registration_number AS registrationNumber,c.sector,c.source_url AS sourceUrl,
      e.source_id AS sourceId,e.adapter_id AS adapterId
    FROM onboarding_tasks t JOIN onboarding_companies c ON c.id=t.company_id JOIN onboarding_entitlements e ON e.capability=t.capability
    WHERE t.capability=? AND c.status='enabled' AND e.collection_allowed=1 AND e.retention_allowed=1
      AND t.status IN ('due','retry_wait') AND (t.next_eligible IS NULL OR t.next_eligible<=?)
    ORDER BY t.phase='backfill' DESC, t.next_eligible, t.id LIMIT ?`).bind(capability, day(now), Math.min(200, limit)).all()).results || [];
  return rows;
}

export async function claim(db, runId, taskIds, { now = Date.now() } = {}) {
  const until = iso(now + LEASE_MS);
  await db.batch(taskIds.map(id => db.prepare(`UPDATE onboarding_tasks SET status='running',lease_run=?,lease_until=?,attempts=attempts+1,last_attempt=?
    WHERE id=? AND (status IN ('due','retry_wait') AND (next_eligible IS NULL OR next_eligible<=?) OR status='running' AND lease_until<?)
      AND company_id IN (SELECT id FROM onboarding_companies WHERE status='enabled') AND capability IN (${ENTITLED})`)
    .bind(runId, until, day(now), id, day(now), iso(now))));
  if (!taskIds.length) return [];
  const marks = taskIds.map(() => '?').join(',');
  return ((await db.prepare(`SELECT id FROM onboarding_tasks WHERE lease_run=? AND status='running' AND id IN (${marks})`).bind(runId, ...taskIds).all()).results || []).map(r => r.id);
}

export async function receipts(db, runId, collector, results, { now = Date.now() } = {}) {
  const out = [];
  for (const r of results) {
    const t = await db.prepare('SELECT id,capability,phase,status,lease_run AS leaseRun,attempts FROM onboarding_tasks WHERE id=?').bind(r.taskId).first();
    const prior = await db.prepare('SELECT status FROM onboarding_receipts WHERE run_id=? AND task_id=?').bind(runId, r.taskId).first();
    if (prior) { out.push({ taskId: r.taskId, recorded: false, replayed: true }); continue; }
    if (!t || t.leaseRun !== runId || t.status !== 'running') { out.push({ taskId: r.taskId, recorded: false, reason: 'not claimed by this run' }); continue; }
    const today = day(now), ok = r.status === 'completed' || r.status === 'no_change';
    const next = ok ? addDays(today, CADENCE_DAYS[t.capability] || 1) : addDays(today, Math.min(7, 2 ** Math.max(0, t.attempts - 1)));
    await db.batch([
      db.prepare(`INSERT INTO onboarding_receipts (run_id,task_id,collector,status,records,from_date,through_date,result_digest,at) VALUES (?,?,?,?,?,?,?,?,?)`)
        .bind(runId, r.taskId, collector, r.status, Number.isSafeInteger(r.records) ? r.records : null, r.from || null, r.through || null, r.resultDigest || null, iso(now)),
      ok
        ? db.prepare(`UPDATE onboarding_tasks SET status='due',phase=CASE WHEN phase='backfill' THEN 'refresh' ELSE phase END,last_success=?,next_eligible=?,
            watermark=COALESCE(?,watermark),lease_run=NULL,lease_until=NULL,reason=? WHERE id=? AND lease_run=?`)
          .bind(today, next, r.through || null, r.status === 'no_change' ? 'no new data at the source' : 'collected', r.taskId, runId)
        : db.prepare(`UPDATE onboarding_tasks SET status='retry_wait',next_eligible=?,lease_run=NULL,lease_until=NULL,reason=? WHERE id=? AND lease_run=?`)
          .bind(next, String(r.error || 'collector failed').slice(0, 300), r.taskId, runId),
    ]);
    out.push({ taskId: r.taskId, recorded: true, nextEligible: next });
  }
  return out;
}

// ---- Public registry (A03 consumer) ----
export async function registry(db) {
  const s = await readState(db);
  const companies = (await db.prepare(`SELECT id,kind,name,mic,symbol,isin,country,sector,status,admitted_generation AS admittedGeneration
    FROM onboarding_companies WHERE status IN ('enabled','paused') ORDER BY id`).all()).results || [];
  const revision = await listingRevision(db);
  // Do not sign a mixture of state from before and after a concurrent write.
  const end = await db.prepare('SELECT generation FROM onboarding_state WHERE singleton=1').first();
  if (s.generation !== end.generation || (revision && revision.generation > end.generation))
    throw new Conflict('stale_generation');
  return { ...(revision ? {listingRevision:revision} : {}), schema: 'stockwatch-company-registry/v1', generation: s.generation, registryDigest: s.registryDigest,
    baseline: { count: s.counts.baseline, digest: s.baselineDigest }, added: companies,
    note: 'Baseline = frozen 521 benchmark listings. "added" lists companies enabled after it; unknown fields are null.' };
}
