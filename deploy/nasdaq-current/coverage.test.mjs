import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import {coverageReport,coverageHtml,coverageSummary,summaryResponse,reportingInventory,expandedCoverageSummary,expandedSummaryResponse} from "./coverage.mjs";
const now=Date.parse("2026-12-03T00:45:00Z");
const inventory=[{id:"A",name:"A",mic:"XOSL",priceDate:"2026-12-01"},{id:"B",name:"B",mic:"XHEL"},{id:"C",name:"C",mic:"XHEL",isin:"FI0009000681"},{id:"D",name:"D <x>",mic:"XSTO"},{id:"E",name:"E",mic:"XETR",priceDate:"2026-12-04"}];
test("exact union, overlap, and missing identities",()=>{
 const d=coverageReport(inventory,{Nasdaq:[{listingId:"B"},{listingId:"A"},{listingId:"unknown"}],Euronext:[{listingId:"B"}],Aquis:[{listingId:"B"}]},[{listingId:"D"}],now);
 assert.deepEqual([d.universe,d.baseline,d.additional,d.combined,d.remaining],[5,1,1,2,3]);
 assert.equal(d.byVenue.reduce((n,x)=>n+x.missing,0),3);
 assert.equal(d.byVenue.reduce((n,x)=>n+x.missingMapped,0),2);
 assert.equal(d.sourceCounts[0].exclusive,0);
 assert.match(coverageHtml(d),/D &lt;x&gt;/);
 assert.match(coverageHtml(d),/Combined dated coverage: 2 \/ 5/);
});
test("duplicate IDs fail closed",()=>assert.throws(()=>coverageReport([...inventory,inventory[0]],{},[],now)));
test("unavailable current sources are not counted",()=>assert.equal(coverageReport(inventory,{Nasdaq:[],Euronext:[],Aquis:[]},[],now).combined,1));

test("aggregate projection omits every security and quote field",async()=>{const d=coverageReport(inventory,{Nasdaq:[{listingId:"B",price:"123.45"}],Euronext:[],Aquis:[],Cboe:[]},[],now);const s=coverageSummary(d);assert.deepEqual([s.covered,s.baseline,s.additional,s.remaining],[2,1,1,3]);assert.equal(s.cohort,"original-500");assert(!("missing" in s));assert(!("byVenue" in s));assert(!JSON.stringify(s).includes("123.45"));const ok=summaryResponse(d,"https://stocks.nordl.dev");assert.equal(ok.headers.get("access-control-allow-origin"),"https://stocks.nordl.dev");assert.equal(ok.headers.get("cache-control"),"no-store");assert.equal(summaryResponse(d,"https://example.com").headers.get("access-control-allow-origin"),null);assert.deepEqual(await ok.json(),s)});

test("real expanded inventory is 521 distinct listings; reference-only additions never fabricate quotes",async()=>{
 const base=JSON.parse(fs.readFileSync(new URL("../../data/listing-coverage-v1.json",import.meta.url),"utf8")).records;
 const extra=JSON.parse(fs.readFileSync(new URL("../../data/grid-listing-expansion-v1.json",import.meta.url),"utf8"));
 const full=reportingInventory(base,extra);
 assert.equal(base.length,500);assert.equal(extra.records.length,21);assert.equal(full.length,521);
 const t=Date.parse("2026-12-05T00:00:00Z");
 const group={Nasdaq:[],Euronext:[],Aquis:[],Cboe:base.filter(r=>!r.priceDate).slice(0,295).map(r=>({listingId:r.id}))};
 const a=coverageReport(base,group,[],t),b=coverageReport(full,group,[],t),d=expandedCoverageSummary(b,a);
 assert.equal(d.universe,521);assert.equal(d.covered,a.combined);assert.equal(d.remaining,a.remaining+21);
 assert.deepEqual(d.expansion,{listings:21,covered:0,remaining:21});
 assert.equal(d.original.universe,500);assert.equal(b.byVenue.reduce((n,x)=>n+x.total,0),521);
 assert.equal(b.missing.filter(x=>x.id.startsWith("grid:")).length,21);
 const response=expandedSummaryResponse(b,a,"https://stocks.nordl.dev");
 assert.equal(response.headers.get("access-control-allow-origin"),"https://stocks.nordl.dev");
 assert.deepEqual(await response.json(),d);
 assert(!JSON.stringify(d).includes(extra.records[0].id));
 assert.match(coverageHtml({...b,cohort:"expanded-research"}),/Full research universe/);
 assert.throws(()=>reportingInventory(base,{...extra,records:[...extra.records,extra.records[0]]}));
 assert.throws(()=>reportingInventory(base,{...extra,records:[{...extra.records[0],priceDate:"2026-12-04"}]}));
});

// Compare the single-pass attribution against a straightforward independent oracle.
test("source attribution matches exhaustive overlap oracle across six feeds",()=>{
 const names=["Nasdaq","Euronext","Aquis","Cboe","LSEG","TRADEcho"];
 const base=Array.from({length:521},(_,i)=>({id:"L"+i,mic:"XHEL",priceDate:i%7===0?"2026-12-01":i%11===0?"2026-12-04":null}));
 for(let trial=0;trial<20;trial++){
  const groups=Object.fromEntries(names.map((name,j)=>[name,base.filter((r,i)=>(i*(j+3)+trial+j)%17<5).flatMap(r=>[{listingId:r.id},{listingId:r.id}]).concat({listingId:"unknown"})]));
  const known=new Set(base.map(r=>r.id)),baseline=new Set(base.filter(r=>r.priceDate==="2026-12-01").map(r=>r.id));
  const sets=Object.fromEntries(names.map(name=>[name,new Set(groups[name].map(r=>r.listingId).filter(id=>known.has(id)))]));
  const expected=names.map(source=>{const rows=[...sets[source]],additional=rows.filter(id=>!baseline.has(id));return {source,observations:rows.length,additionalToBaseline:additional.length,exclusive:additional.filter(id=>names.every(other=>other===source||!sets[other].has(id))).length};});
  const report=coverageReport(base,groups,[],now),union=new Set([...baseline,...Object.values(sets).flatMap(s=>[...s])]);
  assert.deepEqual(report.sourceCounts,expected);assert.equal(report.combined,union.size);assert.equal(report.remaining,base.length-union.size);assert.equal(report.baseline,baseline.size);
 }
});
