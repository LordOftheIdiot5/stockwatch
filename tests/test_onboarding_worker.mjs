// Company onboarding Worker: real migrations (database/0001-0006) on SQLite through a D1-shaped
// adapter, real RS256 Cloudflare Access tokens, real Ed25519 registry signatures. No network.
import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { DatabaseSync } from 'node:sqlite';
import { isinValid } from '../worker/onboarding/identity.js';
import { resetAccessCache } from '../worker/onboarding/access.js';

const { default: worker } = await import(new URL('../worker/index.js', import.meta.url));
const migration = n => readFileSync(new URL(`../database/${n}`, import.meta.url), 'utf8');
const MIGRATIONS = ['0001_core.sql', '0002_research_assets.sql', '0003_financial_history.sql', '0004_news_archive_count.sql', '0005_company_onboarding.sql', '0006_onboarding_baseline.sql'];

// Minimal D1 API over node:sqlite: prepare/bind/first/all/run and atomic batch().
function d1(sqlite) {
  const stmt = (sql, args = []) => ({
    bind: (...a) => stmt(sql, a.map(v => v === undefined ? null : v)),
    first: async () => sqlite.prepare(sql).get(...args) ?? null,
    all: async () => ({ results: sqlite.prepare(sql).all(...args), success: true }),
    run: async () => { const r = sqlite.prepare(sql).run(...args); return { success: true, meta: { changes: Number(r.changes) } }; },
    _exec: () => sqlite.prepare(sql).run(...args),
  });
  return {
    prepare: sql => stmt(sql),
    batch: async list => {
      sqlite.exec('BEGIN');
      try { const out = list.map(s => { s._exec(); return { success: true }; }); sqlite.exec('COMMIT'); return out; }
      catch (e) { sqlite.exec('ROLLBACK'); throw e; }
    },
  };
}
function freshDb() {
  const sqlite = new DatabaseSync(':memory:');
  for (const m of MIGRATIONS) sqlite.exec(migration(m));
  return { sqlite, db: d1(sqlite) };
}

// ---- Cloudflare Access test identity ----
const TEAM = 'nordl-test.cloudflareaccess.com', AUD = 'a'.repeat(64);
const accessKeys = await crypto.subtle.generateKey({ name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-256' }, true, ['sign', 'verify']);
const publicJwk = { ...(await crypto.subtle.exportKey('jwk', accessKeys.publicKey)), kid: 'k1' };
const b64u = b => Buffer.from(b).toString('base64url');
async function accessToken({ email = 'owner@example.com', aud = AUD, iss = `https://${TEAM}`, exp = Math.floor(Date.now() / 1000) + 600, key = accessKeys.privateKey } = {}) {
  const head = b64u(JSON.stringify({ alg: 'RS256', kid: 'k1' })), body = b64u(JSON.stringify({ email, aud: [aud], iss, exp, sub: 'u1' }));
  const sig = await crypto.subtle.sign('RSASSA-PKCS1-v1_5', key, new TextEncoder().encode(head + '.' + body));
  return `${head}.${body}.${b64u(sig)}`;
}
globalThis.fetch = async url => {
  if (url === `https://${TEAM}/cdn-cgi/access/certs`) return new Response(JSON.stringify({ keys: [publicJwk] }), { headers: { 'content-type': 'application/json' } });
  throw new Error('unexpected network call ' + url);
};

const signing = await crypto.subtle.generateKey({ name: 'Ed25519' }, true, ['sign', 'verify']);
const SIGNING_JWK = JSON.stringify(await crypto.subtle.exportKey('jwk', signing.privateKey));
const COLLECTOR = 'c'.repeat(40);
const ORIGIN = 'https://stocks-admin.nordl.dev';
const envFor = db => ({ DB: db, ONBOARDING_ENABLED: '1', ACCESS_TEAM_DOMAIN: TEAM, ACCESS_AUD: AUD, ADMIN_EMAILS: 'owner@example.com',
  COLLECTOR_TOKEN: COLLECTOR, REGISTRY_SIGNING_KEY: SIGNING_JWK });

let txn = 0;
const tx = () => 'tx' + String(++txn).padStart(20, '0');
async function call(env, path, { method = 'GET', body, token, origin = ORIGIN, auth } = {}) {
  const headers = {};
  if (token !== null) headers['cf-access-jwt-assertion'] = token ?? await accessToken();
  if (body !== undefined) headers['content-type'] = 'application/json';
  if (origin) headers.origin = origin;
  if (auth) headers.authorization = auth;
  const res = await worker.fetch(new Request(ORIGIN + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) }), env);
  const type = res.headers.get('content-type') || '';
  return { status: res.status, res, j: type.includes('json') ? await res.json() : await res.text() };
}
const gen = async env => (await call(env, '/admin/api/state')).j.state.generation;

// A valid ISIN for a made-up issuer (check digit computed).
const isin = base => { for (let d = 0; d <= 9; d++) if (isinValid(base + d)) return base + d; throw new Error('isin'); };
const NEW_LISTED = { kind: 'listed', name: 'Fjordlys Kraft ASA', sector: 'Aquaculture', mic: 'XOSL', symbol: 'FJKR', isin: isin('NO001234567'), country: 'NO',
  registrationNumber: '999888777', sourceUrl: 'https://live.euronext.com/en/product/equities/example' };

test('off by default: every onboarding route is 404 and existing API is untouched', async () => {
  const { db } = freshDb();
  for (const p of ['/admin', '/admin/api/state', '/api/registry', '/api/onboarding/work?capability=news'])
    assert.equal((await call({ DB: db }, p)).status, 404, p);
  const health = await worker.fetch(new Request('https://x/api/catalog'), { DB: db });
  assert.equal(health.status, 200);
});

test('Access: signed, right audience/issuer, unexpired and allow-listed email only', async () => {
  resetAccessCache();
  const { db } = freshDb(), env = envFor(db);
  assert.equal((await call(env, '/admin/api/state', { token: null })).status, 403);
  const other = await crypto.subtle.generateKey({ name: 'RSASSA-PKCS1-v1_5', modulusLength: 2048, publicExponent: new Uint8Array([1, 0, 1]), hash: 'SHA-256' }, true, ['sign']);
  for (const bad of [await accessToken({ key: other.privateKey }), await accessToken({ aud: 'b'.repeat(64) }), await accessToken({ iss: 'https://evil.cloudflareaccess.com' }),
    await accessToken({ exp: Math.floor(Date.now() / 1000) - 120 }), await accessToken({ email: 'someone@else.com' }), 'not.a.jwt'])
    assert.equal((await call(env, '/admin/api/state', { token: bad })).status, 403);
  assert.equal((await call({ ...env, ACCESS_AUD: '' }, '/admin/api/state')).status, 503);
  const ok = await call(env, '/admin/api/state');
  assert.equal(ok.status, 200);
  assert.equal(ok.j.you, 'owner@example.com');
  assert.equal(ok.j.state.counts.baseline, 521);
  assert.equal(ok.j.state.generation, 0);
  assert.ok(ok.j.sectors.includes('Aquaculture'));
  const page = await call(env, '/admin');
  assert.equal(page.status, 200);
  assert.match(page.res.headers.get('content-security-policy'), /frame-ancestors 'none'/);
  assert.match(page.j, /Company onboarding/);
  // Generic advertising selectors must not hide the protected admin shell.
  assert.doesNotMatch(page.j, /class="[^"]*\bad-/);
  assert.match(page.j, /<main class="sw-admin-main"/);
  assert.match(page.j, /Review two listing corrections/);
});

test('duplicate check against the frozen 521 baseline', async () => {
  const { db } = freshDb(), env = envFor(db);
  const venue = await call(env, '/admin/api/check', { method: 'POST', body: { company: { ...NEW_LISTED, symbol: 'ANDF' } } });
  assert.equal(venue.j.hard[0].id, 'ANDF.OL');
  const byIsin = await call(env, '/admin/api/check', { method: 'POST', body: { company: { ...NEW_LISTED, mic: 'XETR', symbol: 'ENRX', isin: 'DE000ENER6Y0' } } });
  assert.ok(byIsin.j.hard.some(h => h.id === 'grid:XETR:ENR' && /ISIN/.test(h.reason)));
  const name = await call(env, '/admin/api/check', { method: 'POST', body: { company: { kind: 'unlisted', name: 'Andfjord Salmon AS', sector: 'Aquaculture', country: 'NO', registrationNumber: '123456789', sourceUrl: 'https://example.com/' } } });
  assert.deepEqual(name.j.hard, []);
  assert.deepEqual(name.j.nameMatches.map(m => m.id), ['ANDF.OL']);
  const badIsin = NEW_LISTED.isin.slice(0, 11) + String((+NEW_LISTED.isin.at(-1) + 1) % 10);
  assert.equal(isinValid(badIsin), false);
  const invalid = await call(env, '/admin/api/check', { method: 'POST', body: { company: { ...NEW_LISTED, isin: badIsin } } });
  assert.equal(invalid.status, 400);
  assert.match(invalid.j.errors.join(' '), /checksum/);
  const fresh = await call(env, '/admin/api/check', { method: 'POST', body: { company: NEW_LISTED } });
  assert.deepEqual([fresh.j.hard, fresh.j.nameMatches, fresh.j.id], [[], [], 'listing:XOSL:FJKR']);
});

test('Add & enable: one atomic generation, 13 tasks, audit, CSRF, stale and replay safe', async () => {
  const { sqlite, db } = freshDb(), env = envFor(db);
  const body = { company: NEW_LISTED, enable: true, transactionId: tx(), expectedGeneration: 0 };
  assert.equal((await call(env, '/admin/api/companies', { method: 'POST', body, origin: 'https://evil.example' })).status, 403);
  assert.equal((await call(env, '/admin/api/companies', { method: 'POST', body: { ...body, expectedGeneration: 5 } })).status, 409);
  assert.equal(sqlite.prepare('SELECT count(*) n FROM onboarding_companies').get().n, 0);
  const added = await call(env, '/admin/api/companies', { method: 'POST', body });
  assert.equal(added.status, 200);
  assert.deepEqual([added.j.generation, added.j.id, added.j.status], [1, 'listing:XOSL:FJKR', 'enabled']);
  const again = await call(env, '/admin/api/companies', { method: 'POST', body });
  assert.equal(again.j.replayed, true);
  assert.equal(await gen(env), 1);
  const tasks = sqlite.prepare('SELECT capability,phase,status FROM onboarding_tasks').all();
  assert.equal(tasks.length, 13);
  assert.ok(tasks.every(t => t.status === 'await_entitlement'), 'nothing runs without an approved source');
  assert.equal(tasks.find(t => t.capability === 'historical_prices').phase, 'backfill');
  const audit = sqlite.prepare('SELECT action,actor,generation FROM onboarding_audit').all();
  assert.deepEqual(audit.map(a => ({ ...a })), [{ action: 'add_and_enable', actor: 'owner@example.com', generation: 1 }]);
  // Same company again with a new transaction: blocked as duplicate, generation unchanged.
  const dup = await call(env, '/admin/api/companies', { method: 'POST', body: { ...body, transactionId: tx(), expectedGeneration: 1 } });
  assert.deepEqual([dup.status, dup.j.error], [409, 'duplicate']);
  assert.equal(await gen(env), 1);
  assert.equal(sqlite.prepare('SELECT count(*) n FROM onboarding_baseline').get().n, 521, 'baseline untouched');
});

test('similar names must be confirmed; unlisted company gets no market-data tasks', async () => {
  const { sqlite, db } = freshDb(), env = envFor(db);
  const company = { kind: 'unlisted', name: 'Andfjord Salmon AS', sector: 'Aquaculture', country: 'NO', registrationNumber: '123456789', sourceUrl: 'https://example.com/' };
  const first = await call(env, '/admin/api/companies', { method: 'POST', body: { company, transactionId: tx(), expectedGeneration: 0 } });
  assert.deepEqual([first.status, first.j.error], [409, 'confirm_name_matches']);
  const ok = await call(env, '/admin/api/companies', { method: 'POST', body: { company, confirmNameMatches: ['ANDF.OL'], transactionId: tx(), expectedGeneration: 0 } });
  assert.deepEqual([ok.status, ok.j.id, ok.j.status], [200, 'entity:NO:123456789', 'admitted']);
  const na = sqlite.prepare("SELECT capability FROM onboarding_tasks WHERE status='not_applicable' ORDER BY capability").all().map(r => r.capability);
  assert.deepEqual(na, ['corporate_actions', 'earnings_dividends', 'historical_prices', 'price']);
});

test('source approval, collector claim/receipts, pause, signed registry, withdrawal', async () => {
  const { sqlite, db } = freshDb(), env = envFor(db);
  await call(env, '/admin/api/companies', { method: 'POST', body: { company: NEW_LISTED, enable: true, transactionId: tx(), expectedGeneration: 0 } });
  const second = { ...NEW_LISTED, name: 'Havbris Holding', symbol: 'HAVB', isin: isin('NO009876543'), registrationNumber: '111222333' };
  await call(env, '/admin/api/companies', { method: 'POST', body: { company: second, transactionId: tx(), expectedGeneration: 1 } }); // added, not enabled
  // Approval needs explicit rights confirmation.
  assert.equal((await call(env, '/admin/api/sources/news', { method: 'POST', body: { approve: true, sourceId: 'gdelt', adapterId: 'news-v1', transactionId: tx(), expectedGeneration: 2 } })).status, 400);
  const approved = await call(env, '/admin/api/sources/news', { method: 'POST', body: { approve: true, sourceId: 'gdelt', adapterId: 'news-v1', rightsConfirmed: true, transactionId: tx(), expectedGeneration: 2 } });
  assert.equal(approved.j.generation, 3);
  const status = id => sqlite.prepare("SELECT status FROM onboarding_tasks WHERE company_id=? AND capability='news'").get(id).status;
  assert.equal(status('listing:XOSL:FJKR'), 'due');
  assert.equal(status('listing:XOSL:HAVB'), 'await_entitlement', 'not enabled -> not collected');

  const auth = 'Bearer ' + COLLECTOR;
  assert.equal((await call(env, '/api/onboarding/work?capability=news', { token: null, auth: 'Bearer wrong' })).status, 403);
  const work = await call(env, '/api/onboarding/work?capability=news', { token: null, auth });
  assert.deepEqual(work.j.tasks.map(t => [t.companyId, t.phase, t.sourceId]), [['listing:XOSL:FJKR', 'backfill', 'gdelt']]);
  const taskId = work.j.tasks[0].taskId;
  const claim = await call(env, '/api/onboarding/claim', { method: 'POST', token: null, auth, origin: null, body: { runId: 'run-0001-news', taskIds: [taskId] } });
  assert.deepEqual(claim.j.claimed, [taskId]);
  const other = await call(env, '/api/onboarding/claim', { method: 'POST', token: null, auth, origin: null, body: { runId: 'run-0002-news', taskIds: [taskId] } });
  assert.deepEqual(other.j.claimed, [], 'leased task cannot be claimed twice');
  const result = { taskId, status: 'completed', records: 42, from: '2025-12-01', through: '2026-12-12', resultDigest: 'd'.repeat(64) };
  const rec = await call(env, '/api/onboarding/receipts', { method: 'POST', token: null, auth, origin: null, body: { runId: 'run-0001-news', collector: 'news-v1', results: [result] } });
  assert.equal(rec.j.results[0].recorded, true);
  const replay = await call(env, '/api/onboarding/receipts', { method: 'POST', token: null, auth, origin: null, body: { runId: 'run-0001-news', collector: 'news-v1', results: [result] } });
  assert.equal(replay.j.results[0].replayed, true);
  const t = sqlite.prepare('SELECT phase,status,last_success,next_eligible,watermark,attempts FROM onboarding_tasks WHERE id=?').get(taskId);
  assert.deepEqual([t.phase, t.status, t.watermark, t.attempts], ['refresh', 'due', '2026-12-12', 1]);
  assert.ok(t.next_eligible > t.last_success, 'next refresh scheduled after today');
  assert.deepEqual((await call(env, '/api/onboarding/work?capability=news', { token: null, auth })).j.tasks, [], 'not due again until next_eligible');

  // Public signed registry: enabled/paused companies only, baseline 521, verifiable signature.
  const reg = await call(env, '/api/registry', { token: null });
  assert.equal(reg.res.headers.get('access-control-allow-origin'), '*');
  assert.equal(reg.j.payload.baseline.count, 521);
  assert.deepEqual(reg.j.payload.added.map(c => c.id), ['listing:XOSL:FJKR']);
  const pub = (await call(env, '/api/registry/public-key', { token: null })).j;
  const key = await crypto.subtle.importKey('jwk', pub.jwk, { name: 'Ed25519' }, false, ['verify']);
  const canon = x => x === null || typeof x !== 'object' ? x : Array.isArray(x) ? x.map(canon) : Object.fromEntries(Object.keys(x).sort().map(k => [k, canon(x[k])]));
  assert.ok(await crypto.subtle.verify({ name: 'Ed25519' }, key, Buffer.from(reg.j.signature.value, 'base64url'), new TextEncoder().encode(JSON.stringify(canon(reg.j.payload)))));
  assert.equal(pub.jwk.d, undefined, 'private part never published');

  // Pause removes it from collection; withdrawal returns tasks to waiting.
  const g = await gen(env);
  await call(env, '/admin/api/companies/' + encodeURIComponent('listing:XOSL:FJKR') + '/pause', { method: 'POST', body: { transactionId: tx(), expectedGeneration: g } });
  sqlite.prepare("UPDATE onboarding_tasks SET next_eligible=NULL WHERE id=?").run(taskId);
  assert.deepEqual((await call(env, '/api/onboarding/work?capability=news', { token: null, auth })).j.tasks, []);
  await call(env, '/admin/api/sources/news', { method: 'POST', body: { approve: false, transactionId: tx(), expectedGeneration: g + 1 } });
  assert.equal(status('listing:XOSL:FJKR'), 'await_entitlement');
  assert.equal(sqlite.prepare('SELECT count(*) n FROM onboarding_entitlements').get().n, 0);
});

test('failed collection backs off; migrations re-apply without resetting state', async () => {
  const { sqlite, db } = freshDb(), env = envFor(db), auth = 'Bearer ' + COLLECTOR;
  await call(env, '/admin/api/companies', { method: 'POST', body: { company: NEW_LISTED, enable: true, transactionId: tx(), expectedGeneration: 0 } });
  await call(env, '/admin/api/sources/financials', { method: 'POST', body: { approve: true, sourceId: 'esef', adapterId: 'esef-v1', rightsConfirmed: true, transactionId: tx(), expectedGeneration: 1 } });
  const [task] = (await call(env, '/api/onboarding/work?capability=financials', { token: null, auth })).j.tasks;
  await call(env, '/api/onboarding/claim', { method: 'POST', token: null, auth, origin: null, body: { runId: 'run-fin-0001', taskIds: [task.taskId] } });
  await call(env, '/api/onboarding/receipts', { method: 'POST', token: null, auth, origin: null, body: { runId: 'run-fin-0001', collector: 'esef-v1', results: [{ taskId: task.taskId, status: 'failed', error: 'source timeout' }] } });
  const t = sqlite.prepare('SELECT status,phase,reason,next_eligible FROM onboarding_tasks WHERE id=?').get(task.taskId);
  assert.deepEqual([t.status, t.phase, t.reason], ['retry_wait', 'backfill', 'source timeout']);
  for (const m of MIGRATIONS.slice(4)) sqlite.exec(migration(m));
  assert.equal(await gen(env), 2);
  assert.equal(sqlite.prepare('SELECT count(*) n FROM onboarding_baseline').get().n, 521);
});

test('race: a writer that commits first makes our guarded batch write nothing', async () => {
  const { sqlite, db } = freshDb();
  const racing = { ...db, batch: async list => { sqlite.exec("UPDATE onboarding_state SET generation=generation+1,last_transaction='other-writer' WHERE singleton=1"); return db.batch(list); } };
  const env = envFor(racing);
  const r = await call(env, '/admin/api/companies', { method: 'POST', body: { company: NEW_LISTED, enable: true, transactionId: tx(), expectedGeneration: 0 } });
  assert.deepEqual([r.status, r.j.error], [409, 'stale_generation']);
  for (const t of ['onboarding_companies', 'onboarding_tasks', 'onboarding_audit'])
    assert.equal(sqlite.prepare(`SELECT count(*) n FROM ${t}`).get().n, 0, t);
  assert.equal(sqlite.prepare('SELECT generation FROM onboarding_state').get().generation, 1);
});

test('share-class ticker with a space: URL-safe id, official ticker kept, enable/pause by id works', async () => {
  const { sqlite, db } = freshDb(), env = envFor(db);
  const company = { ...NEW_LISTED, name: 'Klasse Energi AB', mic: 'FNSE', symbol: 'KLAS B', isin: isin('SE001234567'), country: 'SE', registrationNumber: '5560000000' };
  const added = await call(env, '/admin/api/companies', { method: 'POST', body: { company, transactionId: tx(), expectedGeneration: 0 } });
  assert.deepEqual([added.status, added.j.id], [200, 'listing:FNSE:KLAS-B']);
  assert.equal(sqlite.prepare('SELECT symbol FROM onboarding_companies').get().symbol, 'KLAS B');
  const en = await call(env, '/admin/api/companies/' + encodeURIComponent(added.j.id) + '/enable', { method: 'POST', body: { transactionId: tx(), expectedGeneration: 1 } });
  assert.equal(en.status, 200);
  const dup = await call(env, '/admin/api/check', { method: 'POST', body: { company: { ...company, symbol: 'KLAS-B', isin: isin('SE009999999') } } });
  assert.ok(dup.j.hard.some(h => h.id === 'listing:FNSE:KLAS-B'), 'dash and space spellings are the same listing');
});

test('ISIN lookup route: signed-in, same-origin, read-only', async () => {
  const { db, sqlite } = freshDb();
  const env = envFor(db);
  const rec = JSON.parse(readFileSync(new URL('./fixtures/openfigi-lookup.json', import.meta.url), 'utf8'));
  const realFetch = globalThis.fetch;
  globalThis.fetch = async (url, init) => url === 'https://api.openfigi.com/v3/mapping'
    ? new Response(JSON.stringify(rec[JSON.parse(init.body)[0].idValue] || []))
    : realFetch(url, init);
  try {
    const before = await gen(env);
    const r = await call(env, '/admin/api/lookup', { method: 'POST', body: { isin: 'SE0030361606' } });
    assert.equal(r.status, 200);
    assert.deepEqual([r.j.name, r.j.listings[0].mic, r.j.listings[0].symbol, r.j.country], ['Linjemontage I Grastorp AB', 'XSTO', 'LMGAB', 'SE']);
    assert.equal(await gen(env), before, 'lookup changes nothing');
    assert.equal(sqlite.prepare('SELECT count(*) n FROM onboarding_audit').get().n, 0);
    assert.equal((await call(env, '/admin/api/lookup', { method: 'POST', body: { isin: 'NOPE' } })).status, 400);
    assert.equal((await call(env, '/admin/api/lookup', { method: 'POST', body: { isin: 'SE0030361606' }, origin: 'https://evil.example' })).status, 403);
    assert.equal((await call(env, '/admin/api/lookup', { method: 'POST', body: { isin: 'SE0030361606' }, token: null })).status, 403);
  } finally { globalThis.fetch = realFetch; }
});

test('Suggested companies: signed-in only, read-only, drops companies added since', async () => {
  const { db, sqlite } = freshDb();
  const env = envFor(db);
  const doc = { schema: 1, generated: '2026-12-13T05:00:00+00:00', windowDays: 90, items: [
    { name: 'Amplitude Energy Limited', score: 2, articles: 2, coMentioned: ['DOFG.OL'], evidence: [{ headline: 'DOF awarded contract by Amplitude Energy Limited', url: 'https://x.test/a', published: '2026-12-01', ticker: 'DOFG.OL' }, { headline: '<script>', url: 'javascript:alert(1)' }],
      firstSeen: '2026-12-13', resolution: { status: 'listed', lei: 'LEI1', legalName: 'Amplitude Energy Limited', country: 'AU', isin: 'AU0000361909', sourceUrl: 'https://search.gleif.org/#/record/LEI1' } },
    { name: NEW_LISTED.name, score: 1, articles: 1, resolution: { status: 'listed', isin: NEW_LISTED.isin } },
    { name: 'Thule Marine AS', score: 2, articles: 2, resolution: { status: 'weird', country: 'NO', registrationNumber: '912345678' } },
  ], resolutions: { secret: 'not sent' } };
  const realFetch = globalThis.fetch;
  let mode = 'ok';
  globalThis.fetch = async (url, init) => url === 'https://stocks.nordl.dev/data/onboarding-suggestions.json'
    ? (mode === 'ok' ? new Response(JSON.stringify(doc)) : new Response('nope', { status: 404 }))
    : realFetch(url, init);
  try {
    const add = await call(env, '/admin/api/companies', { method: 'POST', body: { company: NEW_LISTED, enable: true, transactionId: tx(), expectedGeneration: 0 } });
    assert.equal(add.status, 200);
    const before = await gen(env);
    const r = await call(env, '/admin/api/suggestions');
    assert.equal(r.status, 200);
    assert.deepEqual(r.j.items.map(x => x.name), ['Amplitude Energy Limited', 'Thule Marine AS'], 'the company added since is dropped');
    assert.equal(r.j.items[0].evidence[1].url, null, 'only https evidence links');
    assert.equal(r.j.items[1].resolution.status, 'needs_human', 'unknown status is never offered as ready');
    assert.equal(r.j.resolutions, undefined);
    assert.equal(await gen(env), before, 'suggestions change nothing');
    assert.equal(sqlite.prepare('SELECT count(*) n FROM onboarding_audit').get().n, 1);
    assert.equal((await call(env, '/admin/api/suggestions', { token: null })).status, 403);
    mode = 'missing';
    const none = await call(env, '/admin/api/suggestions');
    assert.deepEqual([none.status, none.j.error], [502, 'no_suggestions_yet']);
  } finally { globalThis.fetch = realFetch; }
});

test('published evidence is generation-bound, dated and independent of web mentions', async () => {
  const {evidenceSummary}=await import('../worker/onboarding/routes.js');
  const base={schema:1,generation:12,payloadHash:'abc'};
  const d={...base,coverage:{generation:12,total:3},companies:['A','B','C'].map((id,i)=>
    ({id,name:id,kind:i?'unlisted':'listed',members:['key:'+id]}))};
  const h={...base,coverage:{A:{lastPublication:'2026-03-03',lastEvidence:'2026-03-03'},
    B:{lastEvidence:'2025-12-01'},C:{lastEvidence:'2030-01-01'}},
    research:{C:{evidence:{mention:{latest:'2026-03-02'}}}}};
  const now=Date.parse('2026-03-04');
  const result=evidenceSummary(d,h,12,'abc',now);
  assert.deepEqual(result.totals,{recent:1,aging:1,missing:1});
  assert.equal(result.rows[1].publication,null);
  assert.equal(result.rows[1].period,'2025-12-01');
  assert.equal(evidenceSummary(d,base,12,'abc',now).status,'reduced');
  const mixed={...h,coverage:{...h.coverage,B:{lastEvidence:'2026-03-03',lastPublication:'2025-12-01'}}};
  assert.equal(evidenceSummary(d,mixed,12,'abc',now).rows[1].period,'2026-03-03');
  assert.equal(result.rows[2].mention,'2026-03-02');
  assert.equal(evidenceSummary(d,h,13,'abc',now).status,'pending');
  assert.equal(evidenceSummary(d,{...h,payloadHash:'old'},12,'abc',now).status,'pending');
  d.companies[2].members=['key:B'];
  assert.equal(evidenceSummary(d,h,12,'abc',now).status,'pending');
});

test('coverage is signed-in only and never grants, queues or forwards identity', async () => {
  const {db}=freshDb(),env=envFor(db),path='/admin/api/coverage';
  assert.equal((await call(env,path,{token:null})).status,403);
  const old=globalThis.fetch;
  const {digest}=await import('../worker/onboarding/identity.js');
  const reg=(await call(env,'/api/registry')).j.payload;
  const base={schema:1,generation:reg.generation,payloadHash:await digest(reg)};
  let mode='ok',loads=0;
  globalThis.fetch=async (url,options)=>{
    if(!url.startsWith('https://stocks.nordl.dev/data/'))return old(url,options);
    loads++;
    assert.equal(options.headers,undefined);
    assert.equal(options.redirect,'error');
    if(mode==='down')throw Error('offline');
    if(url.endsWith('/company-directory-v1.json'))return Response.json({...base,coverage:{generation:0,total:1},
      companies:[{id:'XYZ',name:'Example',kind:'unlisted',members:['entity:test']}]});
    if(url.endsWith('/company-history-v1.json'))return Response.json({...base,coverage:{XYZ:{needs:['issuerUpdate']}}});
    if(url.endsWith('/unlisted-news-latest-n41.json'))return Response.json({attemptedAt:'2026-12-12T10:00:00Z',provider:{succeeded:0,deferred:25}});
    return new Response('unavailable',{status:503});
  };
  try {
    const result=await call(env,path);
    assert.equal(result.j.status,'published');
    assert.equal(result.j.totals.missing,1);
    assert.equal(result.j.news.deferred,25);
    assert.equal(result.j.news.primary,null);
    assert.equal(loads,4);
    mode='down';
    assert.equal((await call(env,path)).status,503);
    assert.equal(await gen(env),0);
    const s=await call(env,'/admin/api/state');
    assert.deepEqual(s.j.entitlements,[]);
    const page=await call(env,'/admin');
    assert.match(page.j,/Automatic research/);
    assert.match(page.j,/<details[^>]*><summary>Advanced/);
    const js=await call(env,'/admin/app.js');
    assert.doesNotMatch(js.j,/nothing is collected/);
    assert.doesNotThrow(()=>new Function(js.j));
  } finally {globalThis.fetch=old}
});

test('added company controls page beyond the first batch and reject unsafe offsets', async () => {
  const {db}=freshDb(),env=envFor(db);
  const a=await call(env,'/admin/api/companies',{method:'POST',body:{company:NEW_LISTED,enable:true,transactionId:tx(),expectedGeneration:0}});
  assert.equal(a.status,200);
  const page='/admin/api/companies?limit=1&offset=';
  assert.equal((await call(env,page+'0')).j.companies[0].tasks.length,13);
  assert.deepEqual((await call(env,page+'1')).j.companies,[]);
  for(const off of ['-1','1.2','Infinity','NaN'])assert.equal((await call(env,page+off)).status,400);
  assert.equal((await call(env,'/admin/api/companies?limit=501')).status,400);
});

const revisePath = '/admin/api/listing-revision';
const revisionRequest = () => ({method:'POST',body:{transactionId:tx(),expectedGeneration:0,revision:'EIOF-ELLOS-1'}});
test('listing revision is signed once, survives additions and does not change the frozen benchmark or rights', async () => {
  const {db,sqlite} = freshDb(), env=envFor(db);
  const prior=(await call(env,'/api/registry')).j.payload, opts=revisionRequest();
  assert.equal(prior.listingRevision,undefined);
  const result=await call(env,revisePath,opts);
  assert.equal(result.status,200);
  assert.equal(result.j.generation,1);
  assert.equal((await call(env,revisePath,opts)).j.replayed,true);
  assert.equal((await call(env,revisePath,revisionRequest())).status,409);
  const later=revisionRequest(); later.body.expectedGeneration=1;
  assert.equal((await call(env,revisePath,later)).status,409);
  assert.equal(sqlite.prepare("SELECT count(*) AS n FROM onboarding_audit").get().n,1);
  assert.equal(sqlite.prepare("SELECT name FROM onboarding_baseline WHERE id='EIOF.OL'").get().name,'Eiendomsspar');
  for(const table of ['onboarding_companies','onboarding_tasks','onboarding_entitlements'])
    assert.equal(sqlite.prepare('SELECT count(*) AS n FROM '+table).get().n,0);
  const signed=(await call(env,'/api/registry',{token:null})).j;
  const pin=(await call(env,'/api/registry/public-key',{token:null})).j;
  const {verifyRegistry}=await import('../scripts/verify_onboarding_registry.mjs');
  assert.equal((await verifyRegistry(signed,pin,prior)).generation,1);
  const rev=signed.payload.listingRevision;
  assert.equal(rev.generation,1);
  assert.deepEqual(rev.rows.map(r=>r.isin),['NO0010263023','SE0028799429']);
  assert.deepEqual(signed.payload.baseline,prior.baseline);
  const check=await call(env,'/admin/api/check',{method:'POST',body:{company:{...NEW_LISTED,isin:rev.rows[0].isin}}});
  assert.ok(check.j.hard.some(r=>r.id==='EIOF.OL' && r.name==='Eidesvik Offshore ASA'));
  const added=await call(env,'/admin/api/companies',{method:'POST',body:{company:NEW_LISTED,enable:true,expectedGeneration:1,transactionId:tx()}});
  assert.equal(added.status,200);
  assert.deepEqual((await call(env,'/api/registry')).j.payload.listingRevision,rev);
  rev.rows[0].name='Incorrect';
  await assert.rejects(verifyRegistry(signed,pin,prior));
});

test('revision rejects unauthorized, unreviewed, conflicting or changed input without writes', async () => {
  const {db,sqlite}=freshDb(), env=envFor(db);
  for (const o of [{token:null},{origin:'https://example.invalid'}])
    assert.equal((await call(env,revisePath,{...revisionRequest(),...o})).status,403);
  const bad=revisionRequest(); bad.body.revision='other';
  assert.equal((await call(env,revisePath,bad)).status,400);
  assert.equal((await call({...env,REGISTRY_SIGNING_KEY:''},revisePath,revisionRequest())).status,503);
  sqlite.exec("UPDATE onboarding_baseline SET name='not reviewed' WHERE id='ELLOS.ST'");
  assert.equal((await call(env,revisePath,revisionRequest())).status,409);
  assert.equal(await gen(env),0);
  sqlite.exec("UPDATE onboarding_baseline SET name='Ellos' WHERE id='ELLOS.ST'");
  sqlite.exec("UPDATE onboarding_baseline SET isin='NO0010263023' WHERE id='ELLOS.ST'");
  assert.equal((await call(env,revisePath,revisionRequest())).status,409);
  assert.equal(await gen(env),0);
});
