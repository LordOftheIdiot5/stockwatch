// Read-only slice of the discovery verifier. No admission client, secrets or write mode.
import { readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { nameKey, isinValid, validateCandidate } from '../worker/onboarding/identity.js';
import { verifyRegistry } from './verify_onboarding_registry.mjs';

const hold = reason => ({ state: 'review', reason });
function recent(value, now, days) {
  if (typeof value !== 'string' || !/(Z|[+-]\d\d:\d\d)$/.test(value)) return false;
  const age = now - Date.parse(value);
  return age >= 0 && age <= days * 86400000;
}

function leiValid(s) {
  if (!/^[A-Z0-9]{18}\d{2}$/.test(s)) return false;
  return BigInt([...s].map(c => parseInt(c, 36)).join('')) % 97n === 1n;
}

function issuerKey(name) {
  // Hold possible share classes for review even when the baseline only has A/B names.
  return nameKey(nameKey(name).replace(/ (?:CLASS )?[AB](?: SHS)?$/, ''));
}

export async function checkIdentity(item, verifyStatus, now) {
  const r = item?.resolution;
  if (!r || typeof r.lei !== 'string' || typeof r.registrationNumber !== 'string' || !['listed', 'needs_human'].includes(r.status) || !leiValid(r.lei)
      || !r.legalName || !issuerKey(item.name) || issuerKey(item.name) !== issuerKey(r.legalName)
      || !/^[A-Z]{2}$/.test(r.country || '') || !/^[A-Z0-9]{3,40}$/.test(r.registrationNumber || '')
      || r.sourceUrl !== 'https://search.gleif.org/#/record/' + r.lei || !recent(r.checkedAt, now, 30))
    return hold('incomplete or stale legal identity');
  if (r.registrationStatus !== 'ISSUED') return hold('current LEI registration required');
  if (typeof verifyStatus !== 'function') return hold('independent listing evidence required');
  const proof = await verifyStatus(r.lei);
  if (!proof || proof.lei !== r.lei || proof.name !== r.legalName || proof.country !== r.country
      || proof.registrationNumber !== r.registrationNumber || proof.active !== true
      || !recent(proof.asOf, now, 7)
      || !['listed', 'unlisted'].includes(proof.kind))
    return hold('identity or status evidence insufficient');
  if (proof.kind === 'listed'
      ? proof.authority !== 'exchange' || r.status !== 'listed' || r.isin !== proof.isin
      : proof.authority !== 'registry' || proof.explicitlyUnlisted !== true
        || item.tickerMentioned !== false || r.status === 'listed' || r.isin)
    return hold('conflicting or missing listing evidence');
  // A reference check may confirm an identifier without a right to show the mapping.
  if (!proof.publicReferenceAllowed) return hold('Independent identity match. Reference rights require review');
  const validated = validateCandidate(proof);
  if (!validated.ok || !issuerKey(proof.name) || new URL(proof.sourceUrl).hostname === 'search.gleif.org') return hold('invalid reference');
  return {company:validated.company, proof};
}

function load(path) {
  return JSON.parse(readFileSync(new URL(path,import.meta.url),'utf8'));
}

export function authorityReader(legalRecords, sources, now = Date.now()) {
  const legal = structuredClone(legalRecords);
  const feeds = structuredClone(sources);
  return async lei => {
    const matches = legal.filter(r => r.lei === lei);
    if (matches.length !== 1) return [];
    const entity = matches[0];
    const age = now - Date.parse(entity.checkedAt);
    if (!(age >= 0 && age <= 30*86400000) || entity.active !== true || entity.registrationStatus !== 'ISSUED' ||
        !Array.isArray(entity.isins) || !entity.registrationNumber) return [];
    const result = [];
    for (const feed of feeds) {
      if (!['exchange','registry'].includes(feed.authority) || !Array.isArray(feed.records))
        throw Error('invalid authority feed');
      for (const row of feed.records) {
        const listed = feed.authority === 'exchange';
        // Check contradictions before filtering by the relationship inventory. An
        // incomplete ISIN list cannot overrule an exchange record for the same entity.
        const sameCompany = row.lei === lei || (row.country === entity.country &&
          row.registrationNumber === entity.registrationNumber);
        if (listed && (!row.isin || !entity.isins.includes(row.isin))) {
          if (sameCompany) return [];
          continue;
        }
        if (!listed && (row.lei !== lei || row.registrationNumber !== entity.registrationNumber)) {
          if (sameCompany) return [];
          continue;
        }
        const url = new URL(row.sourceUrl);
        const observationAge = now - Date.parse(row.asOf);
        if (!(observationAge >= 0 && observationAge <= 7*86400000) || row.active !== true ||
            (listed && (!isinValid(row.isin) || !/^[A-Z0-9]{4}$/.test(row.mic) ||
                        !row.symbol || typeof row.symbol !== 'string'))) return [];
        if (url.origin !== feed.origin || url.protocol !== 'https:' || url.username || url.password ||
            (row.lei && row.lei !== lei) || (row.country && row.country !== entity.country) ||
            (row.registrationNumber && row.registrationNumber !== entity.registrationNumber) ||
            (listed ? row.mic !== feed.mic || row.securityType !== 'equity' ||
                row.listingStatus !== 'listed' : feed.country !== entity.country ||
                row.listingStatus !== 'unlisted' || row.isin || row.symbol || row.mic))
          return [];
        result.push({lei, name:entity.legalName, registrationNumber:entity.registrationNumber,
          country:entity.country, active:row.active === true, kind:listed?'listed':'unlisted',
          authority:feed.authority, sourceUrl:row.sourceUrl, asOf:row.asOf, sector:row.sector,
          publicReferenceAllowed:feed.publicReferenceAllowed === true,
          ...(listed?{symbol:row.symbol,isin:row.isin,mic:row.mic}:{explicitlyUnlisted:true})});
      }
    }
    return result;
  };
}


// A status match is still only a review decision. Publication and admission require separate rights.
export async function screen(items, directory, sources, now = Date.now()) {
  const records = items.map(x=>x.resolution).filter(r=>r?.lei).map(r=>({
    ...r, active:r.registrationStatus === 'ISSUED', isins:r.isin ? [r.isin] : []
  }));
  const read = authorityReader(records,sources,now);
  const decisions = [];
  for (const item of items) {
    const r = item.resolution;
    const review = reason => decisions.push({key:item.key,status:'needs_human',reason});
    if (r?.lei && r.registrationStatus !== 'ISSUED') { review('Current LEI registration required'); continue; }
    if (!r?.lei) { review(r?.status === 'error' ? 'Identity service unavailable' : 'No unique active legal match'); continue; }
    if (records.filter(x=>x.lei===r.lei).length!==1 ||
        items.some(x=>x!==item && (x.key===item.key || (r.isin && x.resolution?.isin===r.isin) ||
          (r.registrationNumber && x.resolution?.registrationNumber===r.registrationNumber && x.resolution?.country===r.country)))) {
      review('Multiple candidates for one identity'); continue;
    }
    if (directory.some(c=>issuerKey(c.name)===issuerKey(r.legalName) ||
        (r.isin && c.isin===r.isin) || (r.registrationNumber && c.country===r.country && c.registrationNumber===r.registrationNumber))) {
      review('Possible existing company'); continue;
    }
    const check = await checkIdentity(item,async lei => {
      const proofs = await read(lei);
      return proofs.length === 1 ? proofs[0] : null;
    },now);
    if (!check.company) { review(check.reason); continue; }
    decisions.push({key:item.key,status:check.company.kind,reason:'Identity and status matched. Owner review required'});
  }
  return decisions;
}

export async function verifyQueue({snapshot,window}) {
  const prior = load('../data/onboarding-registry.json');
  const verified = await verifyRegistry(snapshot,load('./onboarding_registry_public.json'),prior);
  if (verified.generation !== prior.generation || window.schema !== 1 ||
      !Array.isArray(window.items) || window.items.length > 25) throw Error('directory not synchronized');
  const decisions = await screen(window.items,snapshot.payload.added,load('./onboarding_evidence.json'));
  return {generation:verified.generation,mode:'review',decisions};
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (process.argv.length !== 2) throw Error('review only');
  console.log(JSON.stringify(await verifyQueue(JSON.parse(readFileSync(0,'utf8')))));
}
