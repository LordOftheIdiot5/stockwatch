import test from 'node:test';
import assert from 'node:assert/strict';
import {normalizeIssuer,pageObservations,selectFilingVintages} from '../scripts/shared-edgar.mjs';

function fixture() {
  const cik="0000000001",lastSuccess="2026-12-09T06:08:28Z";
  const records={};
  for(const [accession,filed,value] of [["0000000001-25-000001","2025-03-01",100],["0000000001-26-000002","2026-03-01",105]]){
    const r={tag:"Revenues",unit:"USD",start:"2024-01-01",end:"2024-12-31",filed,accession,form:"10-K",value,sourceUrl:`https://www.sec.gov/Archives/edgar/data/1/${accession.replaceAll("-","")}/${accession}-index.htm`};
    records[[r.tag,r.unit,r.start,r.end,r.accession].join("|")]=r;
  }
  const document={cik,taxonomy:"us-gaap",lastSuccess,records};
  const index={schemaVersion:1,lastAttempt:lastSuccess,issuers:{[cik]:{path:`data/sec-companyfacts/${cik}.json`,lastSuccess,status:"ok",records:2,listingIds:["XNYS:TEST"]}}};
  return {cik,index,document};
}

function checks(assert) {
  const cases=[
    ["preserves distinct filing vintages",()=>{const {cik,index,document}=fixture();const s=normalizeIssuer(index,document,cik);assert.equal(s.observations.length,2);assert.deepEqual(s.observations.map(x=>x.value),[100,105]);assert.notEqual(s.observations[0].id,s.observations[1].id);assert.equal(s.observations[0].start,"2024-01-01");}],
    ["bounded deterministic pages and filters",()=>{const {cik,index,document}=fixture();const s=normalizeIssuer(index,document,cik);const a=pageObservations(s,{limit:1,tag:"Revenues",unit:"USD"});assert.equal(a.total,2);assert.equal(a.nextOffset,1);assert.equal(pageObservations(s,{limit:1,offset:1}).nextOffset,null);assert.equal(pageObservations(s,{tag:"Assets"}).total,0);assert.equal(pageObservations(s,{offset:100}).observations.length,0);assert.throws(()=>pageObservations(s,{limit:251}),/invalid_page/);assert.throws(()=>pageObservations(s,{offset:-1}),/invalid_page/);}],
    ["rejects wrong identity and count",()=>{const {cik,index,document}=fixture();assert.throws(()=>normalizeIssuer(index,{...document,cik:"0000000002"},cik),/mismatch/);assert.throws(()=>normalizeIssuer(index,{...document,records:{}},cik),/record_count/);assert.throws(()=>normalizeIssuer(index,document,"../bad"),/invalid_cik/);}],
    ["rejects malformed dates and precision loss",()=>{const {cik,index,document}=fixture();const r=Object.values(document.records)[0];r.end="2024-02-30";assert.throws(()=>normalizeIssuer(index,document,cik),/invalid_observation/);r.end="2024-12-31";r.value=9007199254740992;assert.throws(()=>normalizeIssuer(index,document,cik),/invalid_observation/);}],
    ["rejects wrong source and key",()=>{const {cik,index,document}=fixture();const r=Object.values(document.records)[0];const original=r.sourceUrl;r.sourceUrl="https://example.com";assert.throws(()=>normalizeIssuer(index,document,cik),/provenance/);r.sourceUrl=original;const k=Object.keys(document.records)[0];delete document.records[k];document.records.bad=r;assert.throws(()=>normalizeIssuer(index,document,cik),/provenance/);}],
    ["retains last successful vintage on later error",()=>{const {cik,index,document}=fixture();index.lastAttempt="2026-12-10T06:08:28Z";index.issuers[cik].status="error:HTTPError";const s=normalizeIssuer(index,document,cik);assert.equal(s.collectionStatus,"error:HTTPError");assert.equal(s.lastSuccess,"2026-12-09T06:08:28Z");assert.equal(s.lastAttempt,index.lastAttempt);}],
    ["rejects path and timestamp mismatches",()=>{const {cik,index,document}=fixture();const m=index.issuers[cik];m.path="../anything";assert.throws(()=>normalizeIssuer(index,document,cik),/invalid_manifest/);m.path=`data/sec-companyfacts/${cik}.json`;assert.throws(()=>normalizeIssuer(index,{...document,lastSuccess:"2026-12-08T00:00:00Z"},cik),/mismatch/);}],
    ["no input mutation or page mutation of snapshot",()=>{const {cik,index,document}=fixture();const before=JSON.stringify({index,document});const s=normalizeIssuer(index,document,cik);const page=pageObservations(s);page.observations[0].value=-999;assert.equal(s.observations[0].value,100);assert.equal(JSON.stringify({index,document}),before);}]
  ];
  return cases;
}

for(const [name,run] of checks(assert)) test(name,run);

// A02-02-01: adversarial serialized snapshot boundary cases.
test("reject forged, duplicate, invalid and future-filed facts before filtering",()=>{
 const {cik,index,document}=fixture();const fresh=()=>normalizeIssuer(index,document,cik);
 const mutations=[
  s=>s.observations.push({...s.observations[0]}),
  s=>s.observations[0].cik="0000000002",
  s=>s.observations[0].sourceUrl="https://example.invalid/",
  s=>s.observations[0].id="forged",
  s=>s.observations[0].value=null,
  s=>s.observations[0].value=Infinity,
  s=>s.observations[0].filed="2026-02-30",
  s=>s.observations[0].filed="2027-01-01",
  s=>s.observations[0].unit="EUR",
  s=>s.observations[0].form="8-K"
 ];
 for(const mutate of mutations){const s=fresh();mutate(s);assert.throws(()=>pageObservations(s,{tag:"Assets"}),/invalid_|provenance/);assert.throws(()=>selectFilingVintages(s,{mode:"as-of",asOf:"2025-01-01"}),/invalid_|provenance/)}
});
test("read projections never copy unknown deserialized row fields",()=>{
 const {cik,index,document}=fixture();const s=normalizeIssuer(index,document,cik);
 s.observations.forEach(r=>{r.untrustedExtra="not projected"});
 assert.equal(pageObservations(s).observations.some(r=>Object.hasOwn(r,"untrustedExtra")),false);
 assert.equal(selectFilingVintages(s).periods.some(p=>p.selectedEvidence.some(r=>Object.hasOwn(r,"untrustedExtra"))),false);
});

test("reviewed SEC period types reject malformed instant and duration facts",()=>{
 for(const [tag,start] of [["Assets","2024-01-01"],["Revenues",null]]){
  const {cik,index,document}=fixture();const key=Object.keys(document.records)[0],r=document.records[key];delete document.records[key];r.tag=tag;r.start=start;document.records[[r.tag,r.unit,r.start??"",r.end,r.accession].join("|")]=r;
  assert.throws(()=>normalizeIssuer(index,document,cik),/invalid_observation_period_type/);
 }
});
