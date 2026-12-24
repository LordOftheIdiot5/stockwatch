// ISIN lookup for the admin form: ask OpenFIGI (already a registered Stockwatch identity source)
// which listings an ISIN has, so the owner only picks the sector. Suggestions only: the owner
// confirms every field, and the normal validation and duplicate checks still run on save.
// One OpenFIGI mapping request per lookup (free tier: 25 requests/minute, 10 jobs/request).
import { isinValid } from './identity.js';

export const OPENFIGI_URL = 'https://api.openfigi.com/v3/mapping';

// Likely venues per ISIN country, most likely first (the home listing wins ties).
const COUNTRY_MICS = {
  SE: ['XSTO', 'FNSE', 'XNGM', 'SSME'], NO: ['XOSL', 'XOAS', 'MERK', 'NOTC'], DK: ['XCSE', 'FNDK'], FI: ['XHEL', 'FNFI'],
  IS: ['XICE', 'FNIS'], DE: ['XETR', 'XFRA'], FR: ['XPAR', 'ALXP'], NL: ['XAMS'], BE: ['XBRU'], IT: ['XMIL'], ES: ['XMAD'],
  PT: ['XLIS'], AT: ['XWBO'], CH: ['XSWX'], GB: ['XLON'], IE: ['XDUB', 'XLON'], LU: ['XAMS', 'XPAR', 'XLUX', 'XBRU'],
  CZ: ['XPRA'], PL: ['XWAR'], KR: ['XKRX', 'XKOS'], TW: ['XTAI', 'ROCO'], IN: ['XNSE', 'XBOM'], HK: ['XHKG'],
  CN: ['XHKG', 'XSHG', 'XSHE'], JP: ['XTKS'], CA: ['XTSE', 'XTSX'], AU: ['XASX'], SG: ['XSES'], IL: ['XTAE'],
};
// ISINs issued outside the listing country (XS, Bermuda, Cayman, Jersey, Guernsey, Cyprus, ...).
const FALLBACK_MICS = ['XOSL', 'XSTO', 'XLON', 'XAMS', 'XPAR', 'XETR', 'XCSE', 'XHEL', 'XSWX'];
// US listings: OpenFIGI's MIC filter is unreliable here, the Bloomberg exchange code is not.
const US_CODES = [['UW', 'XNAS'], ['UQ', 'XNAS'], ['UR', 'XNAS'], ['UN', 'XNYS'], ['UA', 'XASE'], ['UP', 'ARCX']];
const NOT_COUNTRIES = new Set(['XS', 'EU', 'QS', 'XC', 'XA']);
const CURRENCIES = /(SEK|NOK|DKK|EUR|USD|GBP|GBX|CHF|ISK|PLN|CZK|JPY|HKD|KRW|TWD|INR|CAD|AUD)$/;
const LEGAL = new Set(['AB', 'ASA', 'AS', 'A/S', 'AG', 'SA', 'SE', 'NV', 'PLC', 'OYJ', 'ABP', 'SPA', 'HF', 'BV', 'SAS', 'PUBL', 'LLC', 'II', 'III', 'IV', 'AI']);
const MIXED = { GMBH: 'GmbH', KGAA: 'KGaA', LTD: 'Ltd' };
// Trading lines on Swedish MTFs that most main-market shares also have; dropped when a home listing exists.
const SECONDARY = { XNGM: ['XSTO', 'FNSE'], SSME: ['XSTO', 'FNSE'] };

const clean = (s, n) => typeof s === 'string' ? s.trim().slice(0, n) : '';

// "AP MOLLER-MAERSK A/S-B" -> { name: "AP Moller-Maersk A/S", shareClass: "B" }
export function readName(raw) {
  let s = clean(raw, 200).replace(/\s+/g, ' ');
  let shareClass = null;
  const m = s.match(/\s*-\s*(?:CLASS\s+)?([A-D])(?:\s+SHS?)?$/i) || s.match(/\s+(?:CLASS|SER(?:IES)?)\s+([A-D])$/i);
  if (m) { shareClass = m[1].toUpperCase(); s = s.slice(0, m.index).trim(); }
  // Chinese H-share marker ("... CO L-H") is not a ticker class; Bloomberg's trailing "L" is "Ltd".
  const h = !m && s.match(/\s*-\s*H(?:\s+SHS?)?$/i);
  if (h) s = s.slice(0, h.index).trim();
  s = s.replace(/\s+CO\s+L$/i, ' Co Ltd');
  const words = s.split(' ').map(w => {
    if (MIXED[w.toUpperCase()]) return MIXED[w.toUpperCase()];
    if (LEGAL.has(w.toUpperCase()) || (w.length <= 3 && !/[aeiouy]/i.test(w.slice(1)) && w === w.toUpperCase() && w.length > 1)) return w.toUpperCase();
    return w.toLowerCase().replace(/(^|[-'(./&])([a-z])/g, (_, a, b) => a + b.toUpperCase());
  });
  return { name: words.join(' '), shareClass };
}

// Exchange tickers for class shares carry a space ("PEAB B"); OpenFIGI drops it ("PEABB").
export function exchangeTicker(ticker, shareClass) {
  const t = clean(ticker, 40).toUpperCase();
  if (shareClass && t.length > 2 && t.endsWith(shareClass) && !t.includes(' ')) return t.slice(0, -1) + ' ' + shareClass;
  return t;
}

const equity = rows => (Array.isArray(rows) ? rows : []).filter(r => r && r.marketSector === 'Equity' && typeof r.ticker === 'string' && r.ticker);
const best = rows => rows.find(r => r.securityType === 'Common Stock') || rows[0];

export function candidateMics(isin) {
  const cc = isin.slice(0, 2);
  return cc === 'US' ? [] : (COUNTRY_MICS[cc] || FALLBACK_MICS).slice(0, 9);
}

export function buildJobs(isin) {
  return [{ idType: 'ID_ISIN', idValue: isin, marketSecDes: 'Equity' },
    ...candidateMics(isin).map(micCode => ({ idType: 'ID_ISIN', idValue: isin, micCode, marketSecDes: 'Equity' }))];
}

// Turn the OpenFIGI answer (one entry per job, same order) into form suggestions.
export function readAnswer(isin, answer) {
  const all = equity(answer?.[0]?.data);
  const mics = candidateMics(isin);
  const listings = [];
  mics.forEach((mic, i) => {
    const rows = equity(answer?.[i + 1]?.data);
    if (rows.length) listings.push({ mic, row: best(rows) });
  });
  if (isin.startsWith('US')) {
    // Every US share trades on all US venues; the first listing-market code found is the listing.
    for (const [code, mic] of US_CODES) {
      const row = all.find(r => r.exchCode === code);
      if (row) { listings.push({ mic, row }); break; }
    }
  }
  // A currency-suffixed line ("ESGRBSEK" on XNGM) is a secondary trading line, not a listing.
  const real = listings.filter(l => !(CURRENCIES.test(l.row.ticker) && listings.some(o => o !== l && l.row.ticker.startsWith(o.row.ticker)))
    && !(SECONDARY[l.mic] || []).some(home => listings.some(o => o.mic === home)));
  const source = (real[0]?.row || best(all) || null);
  if (!source) return { ok: false, error: 'not_found' };
  const { name, shareClass } = readName(source.name);
  const cc = isin.slice(0, 2);
  const figi = /^[A-Z0-9]{12}$/.test(source.compositeFIGI || '') ? source.compositeFIGI : /^[A-Z0-9]{12}$/.test(source.figi || '') ? source.figi : null;
  return {
    ok: true, isin, name, shareClass,
    country: NOT_COUNTRIES.has(cc) ? null : cc,
    listings: real.map(l => ({ mic: l.mic, symbol: exchangeTicker(l.row.ticker, shareClass), figiTicker: clean(l.row.ticker, 40), exchCode: clean(l.row.exchCode, 40) })),
    sourceUrl: figi ? `https://www.openfigi.com/id/${figi}` : `https://www.openfigi.com/search?simpleSearchString=${isin}`,
    tickerHint: real.some(l => /^(XSTO|FNSE|XNGM|SSME|XCSE|FNDK|XHEL|FNFI)$/.test(l.mic)) && !shareClass
      ? 'If this is an A or B share, the exchange ticker has a space before the class letter (for example ERIC B).' : null,
  };
}

export async function lookupIsin(rawIsin, { fetchImpl = fetch, apiKey = '' } = {}) {
  const isin = String(rawIsin ?? '').trim().toUpperCase();
  if (!isinValid(isin)) return { ok: false, error: 'invalid_isin' };
  const headers = { 'content-type': 'application/json', 'user-agent': 'StockwatchAdmin/1.0 (+https://stocks.nordl.dev)' };
  if (apiKey) headers['x-openfigi-apikey'] = apiKey;
  let res;
  try {
    res = await fetchImpl(OPENFIGI_URL, { method: 'POST', headers, body: JSON.stringify(buildJobs(isin)), signal: AbortSignal.timeout(10000) });
  } catch { return { ok: false, error: 'lookup_unavailable' }; }
  if (res.status === 429) return { ok: false, error: 'lookup_busy' };
  if (!res.ok) return { ok: false, error: 'lookup_unavailable' };
  const text = await res.text();
  if (text.length > 2_000_000) return { ok: false, error: 'lookup_unavailable' };
  let answer;
  try { answer = JSON.parse(text); } catch { return { ok: false, error: 'lookup_unavailable' }; }
  if (!Array.isArray(answer)) return { ok: false, error: 'lookup_unavailable' };
  return readAnswer(isin, answer);
}
