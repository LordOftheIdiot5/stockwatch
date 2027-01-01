// Run against the actual isolated website output, never the repository root.
import {readFileSync,existsSync,lstatSync,readdirSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {resolve,join,relative} from 'node:path';
import {validatePublicSnapshot,reviewInvestorIdentity} from '../sw2/investor-model.mjs';
const target=process.argv[2];if(!target)throw Error('provide isolated public artifact directory');
const root=resolve(target);
const checkout=fileURLToPath(new URL('../',import.meta.url));
if(lstatSync(root).isSymbolicLink() || existsSync(join(root,'.git')) || resolve(checkout)===root)
  throw Error('use a separate Pages artifact');
const required=['investors.html','data/investors-public-v1.json','sw2/investor-model.mjs','sw2/investors-v1.mjs','sw2/investors-v1.css'];
for(const f of required)if(!existsSync(join(root,f))||!lstatSync(join(root,f)).isFile())throw Error('missing public investor asset: '+f);
const prohibited=['data/investor-registry.json','worker/investors','database/0009_investor_intelligence.sql','database/0010_investor_collector_state.sql','docs/INVESTOR-INTELLIGENCE-HANDOVER.md','docs/INVESTOR-INTELLIGENCE-PLAN-RECOVERY.md','docs/INVESTOR-INTELLIGENCE-SCHEDULER.md','docs/INVESTORS-CODEX-HANDOVER.md'];
for(const f of prohibited)if(existsSync(join(root,f)))throw Error('private investor path found in public artifact: '+f);
function scan(path){
 for(const entry of readdirSync(path,{withFileTypes:true})){
  const full=join(path,entry.name),rel=relative(root,full);
  if(entry.isSymbolicLink())throw Error('unexpected public artifact symlink: '+rel);
  if(/magna[ _-]*graecia/i.test(entry.name)||/investor[-_]report/i.test(entry.name))throw Error('private report-like artifact: '+rel);
  const pathKey=rel.replaceAll('\\','/');
  if(/investor/i.test(pathKey) && !required.includes(pathKey))throw Error('unapproved investor asset');
  if(entry.isDirectory())scan(full);
 }
}
scan(root);
for (const file of required) {
  if (!readFileSync(join(root,file)).equals(readFileSync(join(checkout,file)))) {
    throw Error('investor asset differs from the reviewed checkout: '+file);
  }
}
const raw=readFileSync(join(root,'data/investors-public-v1.json'),'utf8');
const snapshot=await validatePublicSnapshot(JSON.parse(raw));
// A second observations key could hide records from JSON.parse while
// leaving private data in the bytes served by the website.
if (snapshot.observations.length || raw.replaceAll('\r\n','\n').trim() !== JSON.stringify(snapshot,null,2)) {
  throw Error('expected the reviewed empty directory projection');
}
console.log('Investor public artifact boundary passed: '+snapshot.investors.length+' groups, '+snapshot.observations.length+' published observations. No private investor paths.');

// This private diagnostic has no position writer or registry input. A
// company graph link can locate a document to check, never an investor.
const directoryKey = s => typeof s === 'string' && s.length>0 && s.length<=160 && s===s.trim() && !/[\x00-\x1f]/.test(s);
const id = s => typeof s === 'string' && /^[A-Za-z0-9_.:-]{1,160}$/.test(s);
const day = s => typeof s === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(s) &&
  Number.isFinite(Date.parse(s)) && new Date(s).toISOString().slice(0,10) === s;
const held = reason => ({status:'held',reason,publicationAllowed:false});

// Rehearse both grants independently against an INVEST3 fixture. The
// filing must prove the legal holder and exact row being licensed. Names,
// co-mentions and issuer percentages never enter this crosswalk.
export function reviewPosition(row, evidence, position, grants, asOf) {
  const identity = reviewInvestorIdentity(row, evidence, asOf);
  if (identity.status !== 'matched') return identity;
  const filing = evidence.filings.find(f=>f.accession===row.accession &&
    f.validFrom<=row.asOf && f.validUntil>=asOf);
  if (!filing) return held('filing-source');
  if (!grants || Object.keys(grants).length!==2 || !Object.hasOwn(grants,'source') ||
      !Object.hasOwn(grants,'row')) return held('permissions');
  const details=['source','accession','rowId','policy','shares','holderName','holderId','role','amendment','verified','verifiedOn'];
  if (!position || Object.keys(position).length!==details.length || !details.every(k=>Object.hasOwn(position,k)) ||
      position.verified!==true || !day(position.verifiedOn) || position.verifiedOn<row.filedOn ||
      position.verifiedOn>asOf || position.accession !== row.accession || position.source !== filing.source ||
      !id(position.rowId) || !id(position.policy) || !Number.isSafeInteger(position.shares) ||
      position.shares <= 0 || !directoryKey(position.holderName) || position.holderId !== row.holderId ||
      position.role !== row.role || position.amendment !== 'original') return held('position-evidence');
  const scope = {policy:position.policy,source:filing.source,accession:row.accession};
  const specific = {...scope,...row,rowId:position.rowId,shares:position.shares,holderName:position.holderName};
  for (const [kind, required] of [['source',scope],['row',specific]]) {
    const grant = grants?.[kind];
    if (!grant || grant.redistribution!==true || grant.withdrawn!==false ||
        Object.keys(grant).length !== Object.keys(required).length+4 ||
        !Object.keys(required).every(k=>Object.hasOwn(grant,k) && grant[k]===required[k])) {
      return held(kind+'-permission');
    }
    if (!day(grant.validFrom) || !day(grant.validUntil) || grant.validFrom>asOf || grant.validUntil<asOf) {
      return held(kind+'-permission-date');
    }
  }
  return {status:'review-only',reason:'synthetic-checks-only',publicationAllowed:false};
}

function uniqueIndex(rows, valid=id) {
  const index = new Map();
  for (const row of rows) {
    if (!valid(row?.id) || index.has(row.id)) throw Error('missing or duplicate evidence ID');
    index.set(row.id,row);
  }
  return index;
}

export function reviewDisclosures(snapshot, graph, directory) {
  if (graph.schemaVersion!==1 || !day(graph.compiledOn) || directory.schema!==1 ||
      !Array.isArray(graph.entities) || !Array.isArray(graph.relationships) ||
      !Array.isArray(directory.companies)) throw Error('invalid public evidence');
  const entities=uniqueIndex(graph.entities), listings=new Map();
  for (const company of uniqueIndex(directory.companies,directoryKey).values()) {
    if (!Array.isArray(company.listingIds) || !Array.isArray(company.members)) throw Error('invalid directory keys');
    for (const key of new Set([company.id,...company.listingIds,...company.members])) {
      if (!directoryKey(key) || listings.has(key)) throw Error('ambiguous directory key');
      listings.set(key,company);
    }
  }
  const report = {
    reviewedThrough:graph.compiledOn, groups:snapshot.investors.length,
    publishedPositions:snapshot.observations.length, publicationAllowed:false,
    equityLinks:0, sourceUrls:0, historical:0, percentageFacts:0,
    routes:{single:0,multiple:0,unresolved:0}, documentReview:[], blocked:[],
    positionReview:'held', missingPositionProof:['dated-group-and-legal-holder','holder-role','exact-share-class-and-shares',
                          'original-or-reconciled-filing','source-and-row-redistribution-grants']
  };
  const sources=new Set();
  for (const r of uniqueIndex(graph.relationships).values()) {
    if (r.type!=='equity_investment') continue;
    report.equityLinks++;
    const owner=entities.get(r.from), target=entities.get(r.to);
    const issuer=listings.get(target?.listingId);
    const count=issuer?.kind==='listed'?issuer.listingIds.length:0;
    const route=count===1?'single':count>1?'multiple':'unresolved';
    report.routes[route]++;
    const reasons=[];
    if (!owner || !target || owner===target) reasons.push('entity');
    if (route!=='single') reasons.push(route==='multiple'?'ambiguous-class':'no-listed-route');
    if (r.status==='historical_holding') report.historical++;
    else reasons.push('not-historical-holding');
    if (Number.isFinite(r.ownershipPercent) && r.ownershipPercent>0 && r.ownershipPercent<=100) report.percentageFacts++;
    else reasons.push('no-capital-percentage');
    if (!day(r.eventOn) || !day(r.disclosedOn) || !day(r.reviewedOn) || r.eventOn>r.disclosedOn ||
        r.disclosedOn>r.reviewedOn || r.reviewedOn>graph.compiledOn) reasons.push('dates');
    if (r.amendment || r.withdrawn || r.superseded || r.restricted || r.history || r.supersededBy) reasons.push('review-version');
    if (r.evidenceStatus!=='issuer_disclosed' || !URL.canParse(r.sourceUrl) ||
        new URL(r.sourceUrl).protocol!=='https:' || typeof r.sourceLocator!=='string' || !r.sourceLocator.trim()) reasons.push('source');
    else sources.add(r.sourceUrl);
    if (reasons.length) report.blocked.push({id:r.id,reasons});
    else report.documentReview.push({id:r.id,from:owner.id,to:target.id,asOf:r.eventOn});
  }
  report.sourceUrls=sources.size;
  return report;
}

if (process.argv[3]==='--evidence-review') {
  // Pinned, public build inputs only. Do not ingest sidecars or emit the
  // underlying rows, public links, names, shares or private grants.
  function readPublic(file) {
    const bytes=readFileSync(join(root,'data',file));
    if (!bytes.equals(readFileSync(join(checkout,'data',file)))) throw Error('unmatched evidence input');
    return JSON.parse(bytes);
  }
  console.log(JSON.stringify(reviewDisclosures(snapshot,readPublic('company-relationships.json'),
                                              readPublic('company-directory-v1.json'))));
}
