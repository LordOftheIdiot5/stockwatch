import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {reviewDirectHolding} from '../scripts/investor_proof.mjs';

const day='2026-06-10';
const check=(p,d=day)=>reviewDirectHolding(p.claim,p.evidence,d);
function packet() {
  const holder={holderId:'legal:1',holderName:'Synthetic Alpha Ltd',role:'direct_registered'};
  const security={issuerId:'company:2',issuerName:'Synthetic Beta Ltd',listingId:'listing:2',
    isin:'ZZ0000000016',mic:'XXXX',shareClass:'ordinary'};
  const document={accession:'fixture:1',source:'https://register.example/report.pdf#page=2',
    sha256:'b'.repeat(64),filedOn:'2026-06-02'};
  const claim={...holder,...security,...document,asOf:'2026-05-31',rowId:'line:4',locator:'p2 table B row 4',shares:21};
  const proof=reviewId=>({reviewId,verified:true,withdrawn:false,verifiedOn:'2026-06-04',
    validFrom:'2026-01-01',validUntil:'2026-12-31'});
  const grant={policy:'fixture:license',redistribution:true};
  const evidence={
    holders:[{...holder,entityType:'legal_entity',reference:'https://register.example/entities/1',...proof('a')}],
    securities:[{...security,reference:'https://exchange.example/security/2',...proof('b')}],
    rows:[{...claim,unit:'shares',filingKind:'share_register',version:'original',...proof('c')}],
    sourceGrants:[{...document,...grant,scope:'source',...proof('d')}],
    rowGrants:[{...claim,...grant,scope:'row',...proof('e')}]
  };
  return {claim,evidence};
}
function hold(p,reason,d=day) {
  const out=check(p,d);
  assert.equal(out.status,'held');
  if (reason) assert.equal(out.reason,reason);
  assert.equal(out.publicationAllowed,false);
  assert.equal(out.collectionAllowed,false);
}

test('synthetic original registered holding yields only a private disposition',()=>{
  const p=packet(),copy=structuredClone(p);
  assert.deepEqual(check(p),{status:'corroborated',reason:'exact-original-row',
    publicationAllowed:false,collectionAllowed:false,privateReviewOnly:true});
  assert.deepEqual(p,copy);
});

test('the original row binds each critical field independently of claim and grant',()=>{
  for (const key of Object.keys(packet().claim)) {
    const p=packet();
    p.evidence.rows[0][key]=key==='shares'?22:'changed';
    hold(p,'filing-row');
  }
});

test('withdrawn, competing, missing, stale or unreviewed evidence stays held',()=>{
  for (const key of Object.keys(packet().evidence)) {
    const missing=packet();
    missing.evidence[key]=[];
    hold(missing,key+'-missing');
    const conflict=packet();
    conflict.evidence[key].push({...conflict.evidence[key][0],withdrawn:true});
    hold(conflict,key+'-ambiguous');
    for (const patch of [{withdrawn:true},{verified:false},{verifiedOn:'2026-06-11'},
      {validUntil:'2026-06-09'},{validFrom:'2026-07-01'},{validUntil:'2026-02-30'},
      {status:'superseded'}]) {
      const p=packet();
      Object.assign(p.evidence[key][0],patch);
      hold(p);
    }
  }
});

test('independent identity and security proofs must cover the exact reporting date',()=>{
  for (const [group,patch] of [
    ['holders',{entityType:'person'}],['holders',{holderName:'Alias'}],['holders',{role:'manager'}],
    ['holders',{validFrom:'2026-06-01'}],['securities',{isin:'ZZ0000000024'}],
    ['securities',{issuerId:'sibling'}],['securities',{shareClass:'B'}],['securities',{mic:'YYYY'}],
    ['securities',{listingId:'listing:3'}],['securities',{validFrom:'2026-06-01'}]
  ]) {
    const p=packet();
    Object.assign(p.evidence[group][0],patch);
    hold(p);
  }
  const p=packet();
  p.evidence.holders[0].reference=p.claim.source.split('#')[0]+'#page=7';
  hold(p,'independent-references');
});

test('13F, manager diagnostics, percentage tables, amendments and unbound sources stay held',()=>{
  for (const patch of [{filingKind:'13F-HR'},{filingKind:'13F-HR/A'},{filingKind:'NAV'},
    {unit:'capital_pct'},{version:'restated'},{version:'amended'},{verifiedOn:'2026-06-01'},
    {source:'https://register.example/new'},{locator:'p2 table B row 5'}]) {
    const p=packet();
    Object.assign(p.evidence.rows[0],patch);
    hold(p,'filing-row');
  }
  hold({claim:{classification:'candidate_only',verifiedHolding:false,reasons:[]}},'claim');
  const p=packet();
  p.claim.source='https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets';
  hold(p,'manager-filing');
});

test('require positive whole shares, plausible dates, explicit role and well formed claim',()=>{
  for (const patch of [{shares:0},{shares:0.2},{shares:-12},{shares:2**53},{shares:'21'},
    {locator:''},{role:'manager'},{holderId:'INV014'},{holderId:'company:2'},{role:'beneficial_owner'},
    {asOf:'2026-02-29'},{asOf:'2026-06-03'},{filedOn:'2026-06-11'},{isin:'ZZ0000000011'},
    {source:'https://invalid.example/foo?secret'},{source:'http://register.example/foo'},
    {source:'https://user@host.example/foo'},{sha256:'123'},{personalOwner:'unknown'}]) {
    const p=packet();
    Object.assign(p.claim,patch);
    hold(p,'claim');
  }
});

test('grants cannot transfer between sources, policies, filings or rows',()=>{
  for (const key of ['sourceGrants','rowGrants']) {
    for (const patch of [{redistribution:false},{sha256:'d'.repeat(64)},{accession:'other'},
      {source:'https://register.example/other'},{policy:'other'},{reviewId:'a'}]) {
      const p=packet();
      Object.assign(p.evidence[key][0],patch);
      hold(p);
    }
  }
  for (const patch of [{rowId:'other'},{holderId:'sibling'},{shares:22},{shareClass:'B'}]) {
    const p=packet();
    Object.assign(p.evidence.rowGrants[0],patch);
    hold(p,'row-grant');
  }
});

// Bad values can be repeated across the original, grants and crosswalk.
// Deliberately change all copies so a mismatch alone cannot pass this test.
function unanimous(patch) {
  const p=packet();
  for (const record of [p.claim,...Object.values(p.evidence).flat()]) {
    for (const [k,v] of Object.entries(patch)) if (Object.hasOwn(record,k)) record[k]=v;
  }
  return p;
}

test('reject shared placeholders, aggregate classes and investor group identifiers',()=>{
  for (const patch of [
    ...['all','ALL_CLASSES','All-Shares','combined','aggregate','mixed','multi.class',
      'Unknown','N.A.','pending','class:unverified','---'].map(shareClass=>({shareClass})),
    {issuerName:'N/A'},{holderName:'Unknown'},{holderId:'missing'},{issuerId:'issuer:pending'},
    {holderId:'INV002'},{issuerId:'inV001'},{holderName:'INV001'},{issuerName:'INV-002'},
    {locator:'unknown'},{rowId:'NA'},{accession:'TBD'},{listingId:'none'},{mic:'NONE'}
  ]) hold(unanimous(patch),'claim');
  hold(unanimous({policy:'pending'}),'source-grant');
});

test('a shared listing must include a matching venue and complete reserved identifier',()=>{
  for (const listingId of ['registry:XOSL:123','ref:XNAS:TEST','REF:XNAS:TEST','RegIstry:XOSL:SYM',
    'registry:XSTO','ref:XSTO:','registry:XSTO:--','registry:XSTO:unknown','ref:XSTO:A:B',
    'ref::BBG','registry','ref:xsto:ABC','REF:XSTO:ABC']) {
    hold(unanimous({listingId,mic:'XSTO'}),'claim');
  }
  for (const shareClass of ['A','B','ordinary','preferred','Series-A','class:B','Class_A']) {
    for (const listingId of ['ref:XSTO:AA-B','registry:XSTO:BBG000000001','listing:2']) {
      const out=check(unanimous({listingId,shareClass,mic:'XSTO'}));
      assert.equal(out.status,'corroborated');
      assert.equal(out.publicationAllowed,false);
    }
  }
});

test('the retained public graph and directory cannot establish a direct investor position',()=>{
  const read=name=>JSON.parse(readFileSync(new URL('../data/'+name+'.json',import.meta.url),'utf8'));
  const graph=read('company-relationships'),snapshot=read('investors-public-v1');
  const links=graph.relationships.filter(r=>r.type==='equity_investment');
  assert.ok(links.length>0);
  assert.ok(links.some(r=>r.status==='historical_holding'));
  assert.equal(snapshot.observations.length,0);
  for (const claim of links) {
    hold({claim,evidence:packet().evidence},'claim',graph.compiledOn);
    const p=packet();
    p.evidence.rows=[claim];
    hold(p,'filing-row');
  }
});
