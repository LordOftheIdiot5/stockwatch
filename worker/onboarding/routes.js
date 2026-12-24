// Company onboarding HTTP routes for the stockwatch-research-api Worker.
//   /admin, /admin/api/*        admin (Cloudflare Access sign-in required, ONBOARDING_ENABLED=1)
//   /api/onboarding/*           existing collectors (Bearer COLLECTOR_TOKEN)
//   /api/registry[/public-key]  public signed list of added companies (for A03 and the site)
// With ONBOARDING_ENABLED unset or not "1", every route here answers 404 and touches nothing.
import { verifyAccess, accessConfigured } from './access.js';
import { CAPABILITIES, validateCandidate, digest, canonicalBytes } from './identity.js';
import * as store from './store.js';
import { adminPage } from './admin-page.js';
import { lookupIsin } from './lookup.js';
import { loadSuggestions } from './suggestions.js';

const MAX_BODY = 20000;
const headers = { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', 'x-content-type-options': 'nosniff' };
const json = (data, status = 200, extra = {}) => new Response(JSON.stringify(data), { status, headers: { ...headers, ...extra } });
const PUBLIC_CORS = { 'access-control-allow-origin': '*' };
const txId = x => typeof x === 'string' && /^[A-Za-z0-9_-]{16,80}$/.test(x);
const runIdOk = x => typeof x === 'string' && /^[A-Za-z0-9_.:-]{8,120}$/.test(x);

export const enabled = env => String(env.ONBOARDING_ENABLED || '') === '1';
export const handles = path => path === '/admin' || path.startsWith('/admin/') || path.startsWith('/api/onboarding/') || path === '/api/registry' || path === '/api/registry/public-key';

async function body(request) {
  if ((request.headers.get('content-type') || '').split(';')[0].trim() !== 'application/json') return null;
  const raw = await request.text();
  if (new TextEncoder().encode(raw).length > MAX_BODY) return null;
  try { const v = JSON.parse(raw); return v && typeof v === 'object' && !Array.isArray(v) ? v : null; } catch { return null; }
}

function failure(e) {
  if (e instanceof store.Conflict) {
    const status = e.code === 'not_found' ? 404 : e.code === 'not_initialised' ? 503 : e.code === 'invalid_status' ? 400 : 409;
    return json({ error: e.code, detail: e.detail ?? null }, status);
  }
  return json({ error: 'server_error' }, 500);
}

// ---- Signing (Ed25519). REGISTRY_SIGNING_KEY = private JWK JSON (Worker secret). ----
let keyCache = null;
async function signingKey(env) {
  const raw = String(env.REGISTRY_SIGNING_KEY || '');
  if (!raw) return null;
  if (keyCache?.raw === raw) return keyCache;
  const jwk = JSON.parse(raw);
  if (jwk.kty !== 'OKP' || jwk.crv !== 'Ed25519' || !jwk.d || !jwk.x) throw new Error('signing key');
  const priv = await crypto.subtle.importKey('jwk', jwk, { name: 'Ed25519' }, false, ['sign']);
  const pub = { kty: 'OKP', crv: 'Ed25519', x: jwk.x };
  keyCache = { raw, priv, pub, kid: (await digest(pub)).slice(0, 16) };
  return keyCache;
}
const b64url = bytes => btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');

async function signed(env, payload) {
  const k = await signingKey(env);
  if (!k) return { payload, signature: null, note: 'unsigned: REGISTRY_SIGNING_KEY not configured' };
  const sig = await crypto.subtle.sign({ name: 'Ed25519' }, k.priv, canonicalBytes(payload));
  return { payload, signature: { alg: 'Ed25519', kid: k.kid, value: b64url(sig), signs: 'canonical JSON of payload (sorted keys)' } };
}

// Admin reads public snapshots as a whole. No names, selected IDs, cookies or
// Access headers are forwarded. Only the local registry determines permissions.
async function readPublished(file) {
  const res = await fetch('https://stocks.nordl.dev/data/' + file + '.json', {
    redirect:'error', signal:AbortSignal.timeout(6000)
  });
  if (!res.ok) throw Error('unavailable');
  return res.json();
}

export function evidenceSummary(directory,history,generation,hash,now=Date.now()) {
  if (!directory || !history || ![directory,history].every(d=>d.schema===1 &&
      d.generation===generation && d.payloadHash===hash) ||
      !Array.isArray(directory.companies) || directory.coverage?.total!==directory.companies.length ||
      directory.coverage.generation!==generation) return {status:'pending',generation};
  if(!history.coverage)return {status:'reduced',generation};
  const seen=new Set(), members=new Set(), totals={recent:0,aging:0,missing:0};
  const rows=[];
  const validDay=value=>typeof value==='string' && /^\d{4}-\d{2}-\d{2}$/.test(value) &&
    Date.parse(value)<=now && new Date(value).toISOString().slice(0,10)===value;
  for(const company of directory.companies){
    const {id,name,kind}=company;
    if(!id || typeof name!=='string' || seen.has(id) || !['listed','unlisted'].includes(kind) ||
       !Array.isArray(company.members) || !Object.hasOwn(history.coverage,id)) return {status:'pending',generation};
    seen.add(id);
    for(const member of company.members){
      if(typeof member!=='string'||members.has(member))return {status:'pending',generation};
      members.add(member);
    }
    const facts=history.coverage[id];
    const date=validDay(facts?.lastEvidence)?facts.lastEvidence:null;
    const review=!date?'missing':Math.floor((now-Date.parse(date))/86400000)>90?'aging':'recent';
    totals[review]++;
    const publication=validDay(facts?.lastPublication)?facts.lastPublication:null;
    const mention=history.research?.[id]?.evidence?.mention?.latest;
    const period=date && (!publication || date>publication) ? date : null;
    rows.push({id,name,kind,members:company.members,review,date,publication,period,
      mention:validDay(mention)?mention:null,filingReview:facts?.needs?.includes('filingReview')===true});
  }
  return {status:'published',generation,totals,rows};
}

async function coverage(db){
  try {
    const [directory,history,unlisted,news]=await Promise.all([
      readPublished('company-directory-v1'),readPublished('company-history-v1'),
      readPublished('unlisted-news-latest-n41').catch(()=>null),
      readPublished('news-universe/index').catch(()=>null)
    ]);
    const snapshot=await store.registry(db);
    const summary=evidenceSummary(directory,history,snapshot.generation,await digest(snapshot));
    if(summary.status==='published'){
      // Operational data is dated separately. Do not join provider attempts to identities.
      const count=x=>Number.isSafeInteger(x)&&x>=0?x:null;
      const stamp=x=>typeof x==='string'&&Number.isFinite(Date.parse(x))?new Date(x).toISOString():null;
      summary.news={unlistedAt:stamp(unlisted?.attemptedAt),deferred:count(unlisted?.provider?.deferred),
        checked:count(unlisted?.provider?.succeeded),at:stamp(news?.generated),
        resume:stamp(news?.webResumeAfter),primary:count(news?.primarySearch?.succeeded)};
    }
    return json(summary);
  } catch {return json({status:'unavailable'},503)}
}

// ---- Admin ----
async function admin(request, env, url) {
  if (!accessConfigured(env)) return json({ error: 'access_not_configured' }, 503);
  const who = await verifyAccess(request, env);
  if (!who) return json({ error: 'sign_in_required' }, 403);
  const db = env.DB;
  const path = url.pathname;
  if (request.method === 'GET') {
    if (path === '/admin' || path === '/admin/') return new Response(adminPage(), { headers: {
      'content-type': 'text/html; charset=utf-8', 'cache-control': 'no-store', 'x-frame-options': 'DENY', 'referrer-policy': 'same-origin',
      'content-security-policy': "default-src 'none'; script-src 'self'; style-src 'self' https://stocks.nordl.dev; img-src 'self' https://stocks.nordl.dev; font-src https://stocks.nordl.dev; connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'" } });
    if (path === '/admin/app.js') return new Response(adminPage.script, { headers: { 'content-type': 'text/javascript; charset=utf-8', 'cache-control': 'no-store' } });
    if (path === '/admin/app.css') return new Response(adminPage.style, { headers: { 'content-type': 'text/css; charset=utf-8', 'cache-control': 'no-store' } });
    try {
      if (path === '/admin/api/coverage') return coverage(db);
      if (path === '/admin/api/state') {
        const [state, entitlements, audit, sectorList] = await Promise.all([store.readState(db), store.listEntitlements(db), store.recentAudit(db), store.sectors(db)]);
        return json({ you: who.email, state, listingRevision:await store.listingRevision(db), entitlements, audit, sectors: sectorList, capabilities: Object.keys(CAPABILITIES) });
      }
      if (path === '/admin/api/companies') {
        const limit=Number(url.searchParams.get('limit')??200),offset=Number(url.searchParams.get('offset')??0);
        if(!Number.isSafeInteger(limit)||limit<1||limit>500||!Number.isSafeInteger(offset)||offset<0)
          return json({error:'invalid_page'},400);
        return json({companies:await store.listCompanies(db,{q:url.searchParams.get('q')||'',limit,offset})});
      }
      if (path === '/admin/api/suggestions') { const r = await loadSuggestions(db); return json(r, r.ok ? 200 : 502); }
    } catch (e) { return failure(e); }
    return json({ error: 'not_found' }, 404);
  }
  if (request.method !== 'POST') return json({ error: 'method_not_allowed' }, 405);
  // CSRF: same-origin only (Access cookie alone is not enough).
  if (request.headers.get('origin') !== url.origin) return json({ error: 'bad_origin' }, 403);
  const b = await body(request);
  if (!b) return json({ error: 'invalid_json' }, 400);
  const meta = async () => ({ actor: who.email, transactionId: b.transactionId, expectedGeneration: b.expectedGeneration, requestDigest: await digest({ path, b }) });
  // Suggestions from OpenFIGI for the form; changes nothing.
  if (path === '/admin/api/lookup') {
    const r = await lookupIsin(b.isin, { apiKey: env.OPENFIGI_API_KEY || '' });
    return json(r, r.ok ? 200 : r.error === 'invalid_isin' ? 400 : r.error === 'not_found' ? 404 : r.error === 'lookup_busy' ? 429 : 502);
  }
  if (path !== '/admin/api/check' && (!txId(b.transactionId) || !Number.isSafeInteger(b.expectedGeneration))) return json({ error: 'transaction_required' }, 400);
  try {
    if (path === '/admin/api/check') {
      const v = validateCandidate(b.company);
      if (!v.ok) return json({ ok: false, errors: v.errors }, 400);
      return json({ ok: true, id: v.company.id, ...(await store.duplicates(db, v.company)) });
    }
    if (path === '/admin/api/listing-revision') {
      if (b.revision !== 'EIOF-ELLOS-1' || Object.keys(b).some(k=>!['expectedGeneration','transactionId','revision'].includes(k)))
        return json({error:'invalid_revision'},400);
      if (!await signingKey(env)) return json({error:'signing_unavailable'},503);
      return json(await store.reviseListings(db,await meta()));
    }
    if (path === '/admin/api/companies') {
      const v = validateCandidate(b.company);
      if (!v.ok) return json({ ok: false, errors: v.errors }, 400);
      const confirm = Array.isArray(b.confirmNameMatches) ? b.confirmNameMatches.filter(x => typeof x === 'string').slice(0, 50) : [];
      return json(await store.admit(db, v.company, { ...(await meta()), confirmNameMatches: confirm, enable: b.enable === true }));
    }
    const m = path.match(/^\/admin\/api\/companies\/([^/]{1,120})\/(enable|pause)$/);
    if (m) return json(await store.setStatus(db, decodeURIComponent(m[1]), m[2] === 'enable' ? 'enabled' : 'paused', await meta()));
    const e = path.match(/^\/admin\/api\/sources\/([a-z_]{2,40})$/);
    if (e) {
      if (!Object.hasOwn(CAPABILITIES, e[1])) return json({ error: 'unknown_capability' }, 400);
      let grant = null;
      if (b.approve === true) {
        const ok = s => typeof s === 'string' && /^[a-z0-9][a-z0-9._-]{1,79}$/.test(s);
        if (!ok(b.sourceId) || !ok(b.adapterId) || b.rightsConfirmed !== true) return json({ error: 'source_and_rights_confirmation_required' }, 400);
        grant = { sourceId: b.sourceId, adapterId: b.adapterId, note: typeof b.note === 'string' ? b.note.slice(0, 300) : null };
      } else if (b.approve !== false) return json({ error: 'approve_true_or_false' }, 400);
      return json(await store.setEntitlement(db, e[1], grant, await meta()));
    }
  } catch (err) { return failure(err); }
  return json({ error: 'not_found' }, 404);
}

// ---- Collectors ----
async function collector(request, env, url) {
  const secret = String(env.COLLECTOR_TOKEN || '').trim();
  if (secret.length < 32) return json({ error: 'not_configured' }, 503);
  if ((request.headers.get('authorization') || '') !== `Bearer ${secret}`) return json({ error: 'forbidden' }, 403);
  const db = env.DB, path = url.pathname;
  try {
    if (path === '/api/onboarding/work' && request.method === 'GET') {
      const cap = url.searchParams.get('capability') || '';
      if (!Object.hasOwn(CAPABILITIES, cap)) return json({ error: 'unknown_capability' }, 400);
      return json({ capability: cap, tasks: await store.dueWork(db, cap, { limit: +url.searchParams.get('limit') || 50 }) });
    }
    if (request.method !== 'POST') return json({ error: 'not_found' }, 404);
    const b = await body(request);
    if (!b || !runIdOk(b.runId)) return json({ error: 'invalid_request' }, 400);
    const ids = Array.isArray(b.taskIds) ? b.taskIds : [];
    if (path === '/api/onboarding/claim') {
      if (!ids.length || ids.length > 100 || ids.some(x => typeof x !== 'string' || !/^[a-f0-9]{64}$/.test(x))) return json({ error: 'invalid_task_ids' }, 400);
      return json({ runId: b.runId, claimed: await store.claim(db, b.runId, ids) });
    }
    if (path === '/api/onboarding/receipts') {
      const rs = Array.isArray(b.results) ? b.results : [];
      const day = x => x == null || (typeof x === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(x));
      if (!rs.length || rs.length > 100 || typeof b.collector !== 'string' || b.collector.length > 80
        || rs.some(r => !r || !/^[a-f0-9]{64}$/.test(r.taskId) || !['completed', 'failed', 'no_change'].includes(r.status) || !day(r.from) || !day(r.through)
          || (r.resultDigest != null && !/^[a-f0-9]{64}$/.test(r.resultDigest)))) return json({ error: 'invalid_results' }, 400);
      return json({ runId: b.runId, results: await store.receipts(db, b.runId, b.collector, rs) });
    }
  } catch (e) { return failure(e); }
  return json({ error: 'not_found' }, 404);
}

export async function handle(request, env, url) {
  if (!enabled(env) || !env.DB) return json({ error: 'not_found' }, 404);
  const path = url.pathname;
  if (path === '/admin' || path.startsWith('/admin/')) return admin(request, env, url);
  if (path.startsWith('/api/onboarding/')) return collector(request, env, url);
  if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: { ...PUBLIC_CORS, 'access-control-allow-methods': 'GET' } });
  if (request.method !== 'GET') return json({ error: 'method_not_allowed' }, 405);
  try {
    if (path === '/api/registry/public-key') {
      const k = await signingKey(env);
      return k ? json({ alg: 'Ed25519', kid: k.kid, jwk: k.pub }, 200, PUBLIC_CORS) : json({ error: 'not_configured' }, 503, PUBLIC_CORS);
    }
    return json(await signed(env, await store.registry(env.DB)), 200, { ...PUBLIC_CORS, 'cache-control': 'public, max-age=60' });
  } catch (e) { return failure(e); }
}
