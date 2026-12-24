// Suggested companies for the onboarding admin.
// scripts/find_onboarding_suggestions.py publishes data/onboarding-suggestions.json on the site
// (names found in stored news, resolved through GLEIF and OpenFIGI). The admin reads it through
// this module, which drops anything added since the file was built. Read-only: nothing is admitted here.
import { nameKey } from './identity.js';

export const SUGGESTIONS_URL = 'https://stocks.nordl.dev/data/onboarding-suggestions.json';
const STATUSES = new Set(['listed', 'unlisted', 'needs_human', 'pending', 'error']);
const str = (x, n = 300) => (typeof x === 'string' && x.length <= n ? x : null);
const https = x => (str(x, 2048) && /^https:\/\//.test(x) ? x : null);

function clean(it) {
  const r = it && typeof it.resolution === 'object' && it.resolution ? it.resolution : {};
  const name = str(it?.name, 200);
  if (!name) return null;
  return {
    name,
    score: Number.isFinite(it.score) ? it.score : 0,
    articles: Number.isSafeInteger(it.articles) ? it.articles : 0,
    coMentioned: Array.isArray(it.coMentioned) ? it.coMentioned.map(x => str(x, 40)).filter(Boolean).slice(0, 5) : [],
    evidence: Array.isArray(it.evidence) ? it.evidence.slice(0, 3).map(e => ({ headline: str(e?.headline, 300), url: https(e?.url), published: str(e?.published, 10), ticker: str(e?.ticker, 40) })).filter(e => e.headline) : [],
    firstSeen: str(it.firstSeen, 10),
    resolution: {
      status: STATUSES.has(r.status) ? r.status : 'needs_human',
      legalName: str(r.legalName, 200), lei: str(r.lei, 20), country: /^[A-Z]{2}$/.test(r.country || '') ? r.country : null,
      isin: /^[A-Z]{2}[A-Z0-9]{9}[0-9]$/.test(r.isin || '') ? r.isin : null,
      registrationNumber: str(r.registrationNumber, 40), sourceUrl: https(r.sourceUrl), reason: str(r.reason, 200),
    },
  };
}

export async function loadSuggestions(db, { fetchImpl = fetch } = {}) {
  let doc;
  try {
    const res = await fetchImpl(SUGGESTIONS_URL, { cf: { cacheTtl: 600 }, signal: AbortSignal.timeout(8000) });
    if (!res.ok) return { ok: false, error: res.status === 404 ? 'no_suggestions_yet' : 'suggestions_unavailable' };
    doc = await res.json();
  } catch {
    return { ok: false, error: 'suggestions_unavailable' };
  }
  const items = (Array.isArray(doc?.items) ? doc.items : []).slice(0, 50).map(clean).filter(Boolean);
  const rows = (await db.prepare('SELECT name_key AS k, isin, entity_id AS e FROM onboarding_companies').all()).results || [];
  const keys = new Set(rows.map(r => r.k)), isins = new Set(rows.map(r => r.isin).filter(Boolean)), entities = new Set(rows.map(r => r.e));
  const fresh = items.filter(it => {
    const r = it.resolution;
    if (keys.has(nameKey(it.name)) || (r.legalName && keys.has(nameKey(r.legalName)))) return false;
    if (r.isin && isins.has(r.isin)) return false;
    if (r.country && r.registrationNumber && entities.has(`entity:${r.country}:${r.registrationNumber}`)) return false;
    return true;
  });
  return { ok: true, generated: str(doc?.generated, 40), windowDays: Number.isSafeInteger(doc?.windowDays) ? doc.windowDays : null, items: fresh };
}
