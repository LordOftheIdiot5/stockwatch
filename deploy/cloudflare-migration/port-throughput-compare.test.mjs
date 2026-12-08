import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import {compareNormalized,reconstructProjection,compareResponse} from "./port-throughput-compare.mjs";
const snapshot=JSON.parse(await fs.readFile(new URL("../../data/shipping-ports.json",import.meta.url),"utf8"));
const expected=snapshot.series.map(s=>({code:s.countryCode,history:s.history}));
test("published projection compares exactly independent of series order",()=>{
  const r=compareNormalized(expected,[...expected].reverse());assert.equal(r.exactParity,true);assert.equal(r.jsObservations,snapshot.source.observations);
});
test("missing point fails parity",()=>{
  const changed=expected.map((s,i)=>i===0?{...s,history:s.history.slice(1)}:s);
  const r=compareNormalized(expected,changed);assert.equal(r.exactParity,false);assert.equal(r.missingInJs.length,1);
});
test("unexpected point fails parity",()=>{
  const r=compareNormalized(expected,[...expected,{code:"TEST",history:[{date:"2025-12-31",value:1}]}]);assert.equal(r.exactParity,false);assert.equal(r.missingInPython.length,1);
});
test("fractional discrepancy fails parity",()=>{
  const changed=expected.map((s,i)=>i===0?{...s,history:s.history.map((p,j)=>j===0?{...p,value:p.value+0.0004}:p)}:s);
  const r=compareNormalized(expected,changed);assert.equal(r.exactParity,false);assert.equal(r.valueDifferences.length,1);
});
test("duplicate point fails closed",()=>assert.throws(()=>compareNormalized(expected,[...expected,expected[0]]),/invalid-normalized-point/));
test("actual Python subprocess and JS parsing of same reconstructed bytes",async()=>{
  const r=await compareResponse(snapshot,reconstructProjection(snapshot));
  assert.equal(r.exactParity,true);assert.equal(r.pythonObservations,snapshot.source.observations);
  assert.equal(r.changeStatus,"unchanged");assert.equal(r.publicationAllowed,false);assert.equal(r.storageWrites,0);
});
test("actual Python rounding now matches and does not invent a revision",async()=>{
  const rows=JSON.parse(new TextDecoder().decode(reconstructProjection(snapshot)));
  rows[1][0].value+=0.0004;
  const r=await compareResponse(snapshot,new TextEncoder().encode(JSON.stringify(rows)));
  assert.equal(r.exactParity,true);assert.equal(r.valueDifferences.length,0);assert.equal(r.changeStatus,"unchanged");assert.equal(r.publicationAllowed,false);
});
