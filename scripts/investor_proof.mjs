// Offline corroboration only. Inputs are separately reviewed records supplied by
// an operator. This checks consistency, never authenticates signatures or files.
// One packet per proposed observation. Supply all competing rows/bindings in
// that scope, including withdrawals. Never preselect by matching the claim.
const result = reason => ({
  status:reason==='exact-original-row'?'corroborated':'held', reason,
  publicationAllowed:false, collectionAllowed:false, privateReviewOnly:true
});
const exact = (value,keys) => value && typeof value==='object' && !Array.isArray(value)
  && Object.keys(value).length===keys.length && keys.every(key=>Object.hasOwn(value,key));
const same = (record,claim,keys) => keys.every(k=>record[k]===claim[k]);
// Agreement across five copies of a placeholder is not independent evidence.
// Normalize only for rejection. Actual claim/proof equality remains exact.
const token = v => v.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]/gu,'');
const missing = new Set(['','na','none','null','unknown','missing','unverified','unresolved',
  'pending','tba','tbd','unspecified','undefined','notavailable','notapplicable','notreported']);
const present = s => !missing.has(token(s));
const id = v => typeof v==='string' && /^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$/.test(v)
  && v.split(':').every(present);
const text = v => typeof v==='string' && v.trim()===v && v.length<=240 && !/\p{C}/u.test(v) && present(v);
const groupId = v => /^inv\d+$/.test(token(v));
const aggregate = /^(?:all|total|combined|aggregate|aggregated|mixed|multiple|multi)(?:shares?|class(?:es)?|shareclass(?:es)?)?$/;
function exactClass(value) {
  return value.split(':').every(part=>!aggregate.test(token(part)));
}
function listingMatches(listing,mic) {
  if (!/^(?:ref|registry)(?:$|:)/i.test(listing)) return true;
  const parts=listing.split(':');
  return parts.length===3 && ['ref','registry'].includes(parts[0]) && parts[1]===mic
    && /^[A-Za-z0-9][A-Za-z0-9_.-]*$/.test(parts[2]);
}
const date = v => typeof v==='string' && /^\d{4}-\d{2}-\d{2}$/.test(v) &&
  Number.isFinite(Date.parse(v)) && new Date(v).toISOString().slice(0,10)===v;

function citation(s) {
  if (!text(s) || /[\\\s]/u.test(s) || !URL.canParse(s)) return false;
  const url=new URL(s);
  return url.protocol==='https:' && !url.username && !url.password && !url.port && !url.search &&
    url.pathname!=='/' && url.href===s && (!url.hash || /^#page=[1-9]\d{0,5}$/.test(url.hash));
}

function isin(s) {
  if (typeof s!=='string' || !/^[A-Z]{2}[0-9A-Z]{9}\d$/.test(s)) return false;
  const digits=s.replace(/[A-Z]/g,c=>String(parseInt(c,36)));
  let sum=0, twice=false;
  for (let i=digits.length-1;i>=0;i--) {
    const n=Number(digits[i])*(twice?2:1);
    sum+=n>9?n-9:n;
    twice=!twice;
  }
  return sum%10===0;
}

const holder=['holderId','holderName','role'];
const security=['issuerId','issuerName','listingId','shareClass','isin','mic'];
const document=['accession','source','sha256','filedOn'];
const fields=[...holder,...security,...document,'asOf','rowId','locator','shares'];
const audit=['reviewId','verified','verifiedOn','withdrawn','validFrom','validUntil'];
const proofs=['holders','securities','rows','sourceGrants','rowGrants'];

function active(record,keys,start,end) {
  return exact(record,[...keys,...audit]) && id(record.reviewId)
    && record.verified===true && record.withdrawn===false
    && date(record.validFrom) && date(record.validUntil) && date(record.verifiedOn)
    && record.validFrom<=start && end<=record.validUntil
    && record.validFrom<=record.verifiedOn && record.verifiedOn<=end;
}

// A direct legal entity can be corroborated without implying a position
// for its founder, family, parent, investor group or investment manager.
export function reviewDirectHolding(claim, evidence, reviewDay) {
  if (!exact(claim,fields) || !date(reviewDay) || !date(claim.asOf) || !date(claim.filedOn)
      || claim.asOf>claim.filedOn || claim.filedOn>reviewDay
      || !['holderId','issuerId','listingId','shareClass','accession','rowId'].every(k=>id(claim[k]))
      || claim.holderId===claim.issuerId || !text(claim.holderName) || !text(claim.issuerName)
      || [claim.holderId,claim.issuerId,claim.holderName,claim.issuerName].some(groupId)
      || !exactClass(claim.shareClass) || !listingMatches(claim.listingId,claim.mic)
      || claim.role!=='direct_registered' || !isin(claim.isin)
      || typeof claim.mic!=='string' || !/^[A-Z0-9]{4}$/.test(claim.mic) || !present(claim.mic)
      || !Number.isSafeInteger(claim.shares) || claim.shares<=0
      || !citation(claim.source) || !text(claim.locator)
      || typeof claim.sha256!=='string' || !/^[a-f0-9]{64}$/.test(claim.sha256)) return result('claim');

  const filingUrl=new URL(claim.source);
  if (/(^|\.)sec\.gov$/i.test(filingUrl.hostname) && /13f|form-13-f/i.test(filingUrl.pathname))
    return result('manager-filing');
  if (!exact(evidence,proofs)) return result('proof-packet');
  for (const key of proofs) {
    if (!Array.isArray(evidence[key]) || !evidence[key].length) return result(key+'-missing');
    if (evidence[key].length!==1) return result(key+'-ambiguous');
  }
  const [owner,instrument,row,sourceGrant,rowGrant]=proofs.map(key=>evidence[key][0]);
  if (!active(owner,[...holder,'entityType','reference'],claim.asOf,reviewDay)
      || owner.entityType!=='legal_entity' || !citation(owner.reference)
      || !same(owner,claim,holder)) return result('legal-holder');
  if (!active(instrument,[...security,'reference'],claim.asOf,reviewDay)
      || !citation(instrument.reference) || !same(instrument,claim,security)) return result('security');

  // Only a direct share register extract qualifies. A 13F, aggregate NAV table,
  // capital percentage or graph edge cannot substitute for a registered row.
  if (!active(row,[...fields,'filingKind','version','unit'],claim.asOf,reviewDay)
      || row.filingKind!=='share_register' || row.version!=='original' || row.unit!=='shares'
      || row.verifiedOn<claim.filedOn || !same(row,claim,fields)) return result('filing-row');
  const refs=[owner.reference,instrument.reference,claim.source].map(url=>url.split('#')[0]);
  if (new Set(refs).size!==refs.length) return result('independent-references');

  // Both source and exact row require separate current, explicit grants,
  // even though a successful match is always withheld from publication.
  for (const [grant,keys,scope] of [[sourceGrant,document,'source'],[rowGrant,fields,'row']]) {
    if (!active(grant,[...keys,'policy','scope','redistribution'],reviewDay,reviewDay)
        || grant.scope!==scope || grant.redistribution!==true || !id(grant.policy)
        || grant.verifiedOn<claim.filedOn || !same(grant,claim,keys)) return result(scope+'-grant');
  }
  if (sourceGrant.policy!==rowGrant.policy) return result('grant-policy');
  if (new Set(proofs.map(key=>evidence[key][0].reviewId)).size!==proofs.length)
    return result('duplicate-review');
  return result('exact-original-row');
}
