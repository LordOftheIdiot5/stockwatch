// Company identity rules, ported from the accepted A02 admission candidate (99ccdd0,
// docs/research/a02-22-real-economy/admission.cjs): canonical IDs, ISIN checksum, MIC and
// symbol shape, and duplicate detection against the frozen 521 benchmark + admitted companies.
// nameKey/symbolKey must stay identical to scripts/build_onboarding_baseline_sql.py.

export const CAPABILITIES = Object.freeze({
  identity: 'listing', price: 'listing', historical_prices: 'listing', news: 'issuer', financials: 'issuer',
  sector: 'issuer', description: 'issuer', operating: 'issuer', issuer_identity: 'issuer',
  corporate_actions: 'security', earnings_dividends: 'listing', contracts_capacity: 'issuer', briefing: 'issuer',
});
// Market-data capabilities have no meaning for a company without a listing.
const LISTED_ONLY = new Set(['price', 'historical_prices', 'corporate_actions', 'earnings_dividends']);
// First run fetches history; everything else starts with a normal refresh.
const BACKFILL = new Set(['historical_prices', 'news', 'financials', 'earnings_dividends', 'corporate_actions']);
// Days between refreshes once a capability is running.
export const CADENCE_DAYS = Object.freeze({
  identity: 30, price: 1, historical_prices: 1, news: 1, financials: 7, sector: 30, description: 30, operating: 7,
  issuer_identity: 30, corporate_actions: 1, earnings_dividends: 1, contracts_capacity: 7, briefing: 1,
});

const LEGAL = new Set(['ASA', 'AS', 'AB', 'PUBL', 'PLC', 'INC', 'LTD', 'LIMITED', 'AG', 'SE', 'OYJ', 'ABP', 'NV', 'SA', 'SPA',
  'CORP', 'CORPORATION', 'CO', 'COMPANY', 'HOLDING', 'HOLDINGS', 'GROUP', 'GMBH', 'KGAA', 'BV', 'LLC', 'A/S']);

export function nameKey(name) {
  const ascii = String(name ?? '').normalize('NFKD').replace(/[^\x00-\x7F]/g, '');
  const words = ascii.toUpperCase().replace(/&/g, ' AND ').replace(/[^A-Z0-9]+/g, ' ').trim().split(' ').filter(Boolean);
  while (words.length > 1 && LEGAL.has(words.at(-1))) words.pop();
  return words.join(' ');
}
export const symbolKey = s => String(s ?? '').toUpperCase().replace(/[^A-Z0-9]/g, '') || null;

export function isinValid(s) {
  if (!/^[A-Z]{2}[A-Z0-9]{9}[0-9]$/.test(s)) return false;
  const digits = [...s].map(c => /[A-Z]/.test(c) ? String(c.charCodeAt(0) - 55) : c).join('');
  return [...digits].reverse().reduce((sum, c, i) => { const n = +c * (i % 2 ? 2 : 1); return sum + Math.floor(n / 10) + n % 10; }, 0) % 10 === 0;
}

const text = (x, max = 200) => typeof x === 'string' && x.trim() === x && x.length > 0 && x.length <= max;
const httpsUrl = x => { if (!text(x, 2048)) return false; try { const u = new URL(x); return u.protocol === 'https:' && !u.username && !u.password; } catch { return false; } };

// Returns {ok:true, company} or {ok:false, errors:[...]}. Never trusts IDs from the client.
export function validateCandidate(input) {
  const c = input && typeof input === 'object' ? input : {};
  const errors = [];
  const kind = c.kind;
  if (!['listed', 'unlisted'].includes(kind)) errors.push('kind must be listed or unlisted');
  if (!text(c.name)) errors.push('company name is required (max 200 characters, no leading/trailing spaces)');
  if (!text(c.sector, 100)) errors.push('sector is required');
  if (!httpsUrl(c.sourceUrl)) errors.push('source link must be an https address (company or exchange page)');
  const country = c.country ? String(c.country) : null;
  if (country && !/^[A-Z]{2}$/.test(country)) errors.push('country must be a 2-letter code, e.g. NO');
  const reg = c.registrationNumber ? String(c.registrationNumber) : null;
  if (reg && !text(reg, 40)) errors.push('registration number is too long');
  let mic = null, symbol = null, isin = null;
  if (kind === 'listed') {
    mic = String(c.mic ?? '').toUpperCase(); symbol = String(c.symbol ?? '').toUpperCase(); isin = String(c.isin ?? '').toUpperCase();
    if (!/^[A-Z0-9]{4}$/.test(mic)) errors.push('exchange MIC must be 4 characters, e.g. XOSL');
    if (!/^[A-Z0-9][A-Z0-9. _-]{0,39}$/.test(symbol)) errors.push('ticker symbol is required');
    if (!isinValid(isin)) errors.push('ISIN is missing or fails its checksum');
  } else if (kind === 'unlisted') {
    if (c.mic || c.symbol || c.isin) errors.push('an unlisted company has no exchange, ticker or ISIN');
    if (!country) errors.push('country is required for an unlisted company');
    if (!reg) errors.push('registration number is required for an unlisted company');
  }
  if (errors.length) return { ok: false, errors };
  const entityId = country && reg ? `entity:${country}:${reg}` : `entity:isin:${isin}`;
  // Share-class tickers such as Nasdaq Nordic "ESGR B" keep their official form for display;
  // the id uses a dash so it stays one URL-safe token (listing:FNSE:ESGR-B).
  const id = kind === 'listed' ? `listing:${mic}:${symbol.replace(/[ _]+/g, '-')}` : entityId;
  return { ok: true, company: {
    id, kind, name: c.name, nameKey: nameKey(c.name), entityId, securityId: kind === 'listed' ? `security:${isin}` : null,
    mic, symbol, symbolKey: symbolKey(symbol), isin, country, registrationNumber: reg, sector: c.sector,
    venue: text(c.venue, 100) ? c.venue : null, sourceUrl: c.sourceUrl,
  } };
}

// Research tasks for a new company: one per capability (13), as in the A02 lifecycle.
export function planTasks(company) {
  return Object.entries(CAPABILITIES).map(([capability, scope]) => {
    const na = company.kind === 'unlisted' && LISTED_ONLY.has(capability);
    return { capability, scope: company.kind === 'unlisted' && capability === 'identity' ? 'issuer' : scope,
      phase: na ? 'not_applicable' : BACKFILL.has(capability) ? 'backfill' : 'refresh',
      status: na ? 'not_applicable' : 'await_entitlement',
      reason: na ? 'not applicable to an unlisted company' : 'waiting for an approved source for this capability' };
  });
}

export const addDays = (day, n) => new Date(Date.parse(day + 'T00:00:00Z') + n * 86400000).toISOString().slice(0, 10);

// Canonical JSON + SHA-256 (hex), matching the A02 digest convention (sorted keys).
const canon = x => x === null || typeof x === 'boolean' || typeof x === 'string' || Number.isFinite(x) ? x
  : Array.isArray(x) ? x.map(canon) : x && typeof x === 'object' ? Object.fromEntries(Object.keys(x).sort().map(k => [k, canon(x[k])])) : null;
export const canonicalBytes = x => new TextEncoder().encode(JSON.stringify(canon(x)));
export async function digest(x) {
  const h = await crypto.subtle.digest('SHA-256', canonicalBytes(x));
  return [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, '0')).join('');
}
