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

// Preserve the exact register text for the authority comparison.
function registrationValid(country, value) {
  return /^[A-Z0-9]{3,40}$/.test(value) ||
    (['NO','AU'].includes(country) && /^\d{3} \d{3} \d{3}$/.test(value)) ||
    (country === 'CA' && /^\d{6,7}-\d$/.test(value)) ||
    (country === 'DE' && /^HR[AB] [0-9]{1,12}$/.test(value)) ||
    (country === 'AT' && /^[0-9]{1,9}[a-z]$/.test(value));
}

// Formatting differences can block duplicates, never establish a positive match.
function sameRegistration(a,b) {
  if(!a.registrationNumber || !b.registrationNumber || a.country!==b.country)return false;
  const key=s=>String(s).replace(/[ .-]/g,'').toUpperCase();
  return key(a.registrationNumber)===key(b.registrationNumber) ||
    (a.country==='JP' && ((a.registeredAs && key(a.registeredAs)===key(b.registrationNumber)) ||
      (b.registeredAs && key(b.registeredAs)===key(a.registrationNumber))));
}

export async function checkIdentity(item, verifyStatus, now) {
  const r = item?.resolution;
  if (r?.ambiguousSecurities) return hold('Multiple or unresolved securities');
  if (!r || typeof r.legalName !== 'string' || typeof item.name !== 'string' ||
      typeof r.lei !== 'string' || typeof r.registrationNumber !== 'string' || !['listed', 'needs_human'].includes(r.status) || !leiValid(r.lei)
      || !r.legalName || !issuerKey(item.name) || issuerKey(item.name) !== issuerKey(r.legalName)
      || !/^[A-Z]{2}$/.test(r.country || '') || !registrationValid(r.country, r.registrationNumber)
      || r.sourceUrl !== 'https://search.gleif.org/#/record/' + r.lei || !recent(r.checkedAt, now, 30))
    return hold('incomplete or stale legal identity');
  // A group, subsidiary or share-class suffix can hide a distinct legal entity.
  // Relax names for duplicate screening only.
  const fullName = s => s.normalize('NFKC').toUpperCase().replace(/[^\p{L}\p{N}]/gu,'');
  if (fullName(item.name) !== fullName(r.legalName)) return hold('legal name needs review');
  if (r.registrationStatus !== 'ISSUED') return hold('current LEI registration required');
  if (typeof verifyStatus !== 'function') return hold('independent listing evidence required');
  const proof = await verifyStatus(r.lei);
  if (!proof || proof.lei !== r.lei || proof.name !== r.legalName || proof.country !== r.country
      || proof.registrationNumber !== r.registrationNumber || proof.active !== true
      || !recent(proof.asOf, now, 7)
      || !['listed', 'unlisted'].includes(proof.kind))
    return hold('identity or status evidence insufficient');
  if (proof.kind === 'listed'
      ? !['exchange','regulator'].includes(proof.authority) || r.status !== 'listed' || r.isin !== proof.isin
      : proof.authority !== 'registry' || proof.explicitlyUnlisted !== true
        || item.tickerMentioned !== false || r.status === 'listed' || r.isin)
    return hold('conflicting or missing listing evidence');
  // A reference check may confirm an identifier without a right to show the mapping.
  if (proof.publicReferenceAllowed !== true) return hold('Independent identity match. Reference rights require review');
  const validated = validateCandidate(proof);
  if (!validated.ok || !issuerKey(proof.name) || new URL(proof.sourceUrl).hostname === 'search.gleif.org') return hold('invalid reference');
  return {company:validated.company, proof};
}

function load(path) {
  return JSON.parse(readFileSync(new URL(path,import.meta.url),'utf8'));
}

const EDINET='https://disclosure2dl.edinet-fsa.go.jp';
function validOfficial(feed,r,now){
  if(feed.publicReferenceAllowed!==true || !recent(r.asOf,now,3) ||
     !r.lei || !r.legalName || !r.registrationNumber || !r.sector || !r.country || r.active!==true)return false;
  if(feed.authority==='regulator'){
    if(feed.origin!=='https://data.sec.gov'||feed.license!=='https://www.sec.gov/about/webmaster-frequently-asked-questions'||
       !['XNAS','XNYS'].includes(feed.mic)||feed.mic!==r.mic||!/^\d{10}$/.test(r.cik)||!/^\d{4}$/.test(r.sic)||
       r.sourceUrl!==feed.origin+'/submissions/CIK'+r.cik+'.json'||!Array.isArray(r.evidence))return false;
    if(r.country==='CA'){
      const filed=r.foreignDate+'T00:00:00Z';
      return r.incorporation==='Z4' && /^\d{6,7}-\d$/.test(r.registrationNumber) &&
        r.listingStatus==='listed' && r.securityType==='equity' && /^[A-Z]{1,5}$/.test(r.symbol||'') &&
        r.isin?.startsWith('CA') && isinValid(r.isin) && ['6-K','40-F'].includes(r.foreignForm) &&
        /^\d{4}-\d{2}-\d{2}$/.test(r.foreignDate) && recent(filed,Date.parse(new Date(r.asOf).toISOString().slice(0,10)),180) &&
        new Date(filed).toISOString().slice(0,10)===r.foreignDate &&
        r.evidence.length===1 && r.evidence[0]==='https://www.sec.gov/files/company_tickers_exchange.json';
    }
    if(r.country==='US')return r.isin?.startsWith('US')&&r.evidence[0]==='https://www.sec.gov/files/company_tickers_exchange.json';
    return r.country==='IT'&&r.lei==='8156003EE5CFCCBBEB31'&&r.isin==='IT0005717696'&&r.cik==='0002004711'&&
      r.mic==='XNAS'&&r.registrationNumber==='08931860962'&&r.symbol==='BSP'&&r.sic==='7370'&&
      r.evidence.length===3&&r.evidence[0]==='https://www.sec.gov/Archives/edgar/data/2004711/000135445726000631/BSP_8A_Cert_2004711.pdf'&&
      r.evidence[1]==='https://www.sec.gov/Archives/edgar/data/2004711/000110465926054644/filename5.htm'&&
      r.evidence[2]==='https://www.sec.gov/Archives/edgar/data/2060280/000094040026047100/primary_doc.xml';
  }
  return feed.authority==='registry'&&feed.origin===EDINET&&r.sourceUrl===EDINET+'/searchdocument/codelist/Edinetcode.zip'&&
    feed.country==='JP'&&r.country==='JP'&&/^\d{13}$/.test(r.registrationNumber)&&/^E\d{5}$/.test(r.edinet)&&
    r.listingStatus==='unlisted'&&!r.symbol&&!r.isin&&!r.mic&&recent(r.sourceDate+'T00:00:00+09:00',now,5)&&
    feed.license==='https://www.digital.go.jp/en/resources/open_data/public_data_license_v1.0'&&
    feed.credit==='Nordl adaptation of FSA Japan EDINET code list, PDL 1.0';
}

// Only trusted reference data, never a discovery-provided URL or permission.
export function officialSources(doc,now=Date.now()){
  if (doc?.schema!==1||!Array.isArray(doc.sources)||doc.sources.length>6||!recent(doc.generated,now,3))return [];
  // A rejected feed might contradict another feed in this same publication.
  return doc.sources.every(s=>Array.isArray(s?.records)&&s.records.length>0&&s.records.length<=50&&
    s.records.every(r=>r?.asOf===doc.generated && validOfficial(s,r,now))) ? doc.sources : [];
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
      if (!['exchange','registry','regulator'].includes(feed.authority) || !Array.isArray(feed.records))
        throw Error('invalid authority feed');
      for (const row of feed.records) {
        const listed = feed.authority !== 'registry';
        // Check contradictions before filtering by the relationship inventory. An
        // incomplete ISIN list cannot overrule an exchange record for the same entity.
        const sameCompany = row.lei === lei || sameRegistration(row,entity);
        if (listed && (!row.isin || !entity.isins.includes(row.isin))) {
          if (sameCompany) return [];
          continue;
        }
        if (!listed && (row.lei !== lei || row.registrationNumber !== entity.registrationNumber)) {
          if (sameCompany) return [];
          continue;
        }
        if (row.legalName && row.legalName !== entity.legalName) return [];
        if (feed.authority==='regulator' && (row.lei!==lei || row.legalName!==entity.legalName ||
            row.registrationNumber!==entity.registrationNumber || row.country!==entity.country ||
            !validOfficial(feed,row,now))) return [];
        if (feed.origin===EDINET) {
          if (!validOfficial(feed,row,now)||row.legalName!==entity.legalName) return [];
          if (entity.nativeLegalName || entity.registrationAuthority || entity.registeredAs || row.registeredAs) {
            if (!entity.nativeLegalName || entity.registrationAuthority!=='RA000412' ||
                !/^\d{4}-\d{2}-\d{6}$/.test(row.registeredAs) || row.registeredAs!==entity.registeredAs) return [];
            const base=row.registeredAs.replaceAll('-','');
            const total=[...base].reverse().reduce((s,n,i)=>s+Number(n)*(1+i%2),0);
            if(String(9-total%9)+base!==row.registrationNumber)return [];
          }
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
// Compare the actual identity and reference across daily jobs, even when the
// authority has refreshed its timestamp. This checksum conveys no permission.
async function matchReceipt(p) {
  const values = [p.lei,p.name,p.country,p.registrationNumber,p.kind,p.authority,p.sourceUrl,
    p.sector,p.isin,p.mic,p.symbol,p.explicitlyUnlisted];
  const bytes = new TextEncoder().encode(JSON.stringify(values));
  const sum = await crypto.subtle.digest('SHA-256',bytes);
  return {matchHash:Array.from(new Uint8Array(sum),b=>b.toString(16).padStart(2,'0')).join(''),asOf:p.asOf};
}

export async function screen(items, directory, sources, now = Date.now()) {
  if(!Array.isArray(items)||items.length>50)throw Error('invalid discovery window');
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
        items.some(x=>x!==item && (x.key===item.key ||
          (issuerKey(r.legalName) && [x.name,x.resolution?.legalName].some(n=>issuerKey(n)===issuerKey(r.legalName))) ||
          (r.isin && x.resolution?.isin===r.isin) ||
          sameRegistration(r,x.resolution || {})))) {
      review('Multiple candidates for one identity'); continue;
    }
    if (directory.some(c=>c.lei===r.lei ||
        [c.name,...(c.aliases || [])].some(n=>issuerKey(n)===issuerKey(r.legalName) ||
          (r.isin && n===r.isin)) ||
        (r.isin && c.isin===r.isin) || sameRegistration(r,c))) {
      review('Possible existing company'); continue;
    }
    const check = await checkIdentity(item,async lei => {
      const proofs = await read(lei);
      return proofs.length === 1 ? proofs[0] : null;
    },now);
    if (!check.company) { review(check.reason); continue; }
    const p = check.proof;
    if (p.kind==='listed' && directory.some(c=>c.mic===p.mic && c.symbol &&
        c.symbol.toUpperCase()===p.symbol.toUpperCase())) {
      review('Existing exchange symbol'); continue;
    }
    decisions.push({key:item.key,status:check.company.kind,verification:await matchReceipt(p),
      reason:'Identity and status matched. Admission requires a fresh HQ check'});
  }
  return decisions;
}

export function reviewDirectory(directory, verified, coverage, added) {
  const rows = directory?.companies;
  if (directory?.schema !== 1 || directory.generation !== verified.generation ||
      directory.payloadHash !== verified.payloadHash || !Array.isArray(rows) ||
      coverage?.generation !== verified.generation || coverage.total !== rows.length ||
      coverage.total !== coverage.listed + coverage.unlisted ||
      ['generation','listed','unlisted','total'].some(k=>directory.coverage?.[k] !== coverage[k]) ||
      ['listed','unlisted'].some(k=>rows.filter(r=>r.kind===k).length !== coverage[k]) ||
      rows.some(r=>!r.id || !r.name || !Array.isArray(r.aliases)) ||
      new Set(rows.map(r=>r.id)).size !== rows.length)
    throw Error('directory projection out of sync');
  // Include admitted records even before they are enabled on the public site.
  return [...rows, ...added];
}

export async function verifyQueue({snapshot,window}) {
  const prior = load('../data/onboarding-registry.json');
  const verified = await verifyRegistry(snapshot,load('./onboarding_registry_public.json'),prior);
  if (verified.generation !== prior.generation || window.schema !== 1 ||
      !Array.isArray(window.items) || window.items.length > 50) throw Error('directory not synchronized');
  const extra=officialSources(load('../data/official-directory-evidence-v1.json'));
  const directory = reviewDirectory(load('../data/company-directory-v1.json'),verified,
                                    prior.companyCoverage,snapshot.payload.added);
  const decisions = await screen(window.items,directory,[...load('./onboarding_evidence.json'),...extra]);
  return {generation:verified.generation,payloadHash:verified.payloadHash,mode:'review',decisions};
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  if (process.argv.length !== 2) throw Error('review only');
  console.log(JSON.stringify(await verifyQueue(JSON.parse(readFileSync(0,'utf8')))));
}
