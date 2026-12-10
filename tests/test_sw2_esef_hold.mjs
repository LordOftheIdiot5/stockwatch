import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
const read = p => JSON.parse(readFileSync(new URL("../"+p, import.meta.url),"utf8"));
const code = readFileSync(new URL("../sw2/common-v2.js",import.meta.url),"utf8");
const {universe,applyHeldAnnualFigures} = await import("data:text/javascript;base64,"+Buffer.from(code).toString("base64"));
const sec=read("data/fundamentals-sec-v1.json"), fund=read("data/fundamentals-esef-v1.json"),listing=read("data/listing-coverage-v1.json"),grid=read("data/grid-listing-expansion-v1.json");
function cases(universe,applyHeldAnnualFigures,sec,fund,listing,grid,assert){
 const clone=x=>JSON.parse(JSON.stringify(x)),out=[];
 const run=(n,f)=>{f();out.push(n)};
 const expected=sec.companies.flatMap(x=>x.listingIds).sort();
 run("exact SEC listing coverage retained",()=>assert.deepEqual(universe({listing,grid,sec,fund}).filter(u=>u.fund).map(u=>u.id).sort(),expected));
 run("ESEF stale payload ignored",()=>assert.deepEqual(universe({listing,grid,sec,fund}),universe({listing,grid,sec,fund:null})));
 run("ESEF only no figures",()=>assert.ok(universe({listing,grid,fund}).every(u=>!u.fund&&!u.fundamentalsAvailable)));
 run("missing datasets clear inherited coverage",()=>{const rows=[{id:"x",fund:{metrics:{revenue:"999"}},fundamentalsAvailable:true}];applyHeldAnnualFigures(rows,null);assert.ok(!rows[0].fund&&!rows[0].fundamentalsAvailable);});
 run("actual SEC values preserved",()=>{const rows=universe({listing,grid,sec,fund});for(const f of sec.companies)for(const id of f.listingIds){const u=rows.find(x=>x.id===id);assert.deepEqual(u.fund,{...f,kind:"sec"});assert.equal(u.fundamentalsAvailable,true);}});
 run("wrong envelope rejected",()=>assert.ok(universe({listing,grid,sec:fund}).every(u=>!u.fund)));
 run("duplicate SEC listing quarantined",()=>{const q=clone(sec);q.companies.push(q.companies[0]);const id=q.companies[0].listingIds[0];assert.ok(!universe({listing,grid,sec:q}).find(u=>u.id===id).fund);});
 run("invalid metric rejected",()=>{const q=clone(sec);q.companies[0].metrics.revenue=null;assert.ok(!universe({listing,grid,sec:q}).find(u=>u.id===q.companies[0].listingIds[0]).fund);});
 run("wrong filing source rejected",()=>{const q=clone(sec);q.companies[0].filings[0].url="https://example.invalid/";assert.ok(!universe({listing,grid,sec:q}).find(u=>u.id===q.companies[0].listingIds[0]).fund);});
 run("original inputs preserved",()=>{const before=JSON.stringify([sec,fund,listing,grid]);universe({listing,grid,sec,fund});assert.equal(JSON.stringify([sec,fund,listing,grid]),before);});
 return out;
}
test("shared financial containment using retained inputs",()=>assert.equal(cases(universe,applyHeldAnnualFigures,sec,fund,listing,grid,assert).length,10));
