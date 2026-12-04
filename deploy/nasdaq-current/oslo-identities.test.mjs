import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import {reviewedOslo} from "./oslo-identities.mjs";
const load=p=>JSON.parse(fs.readFileSync(new URL("../../"+p,import.meta.url),"utf8"));
test("reviewed Oslo identity projection preserves coverage denominator and legacy IDs",()=>{
 const base=load("data/listing-coverage-v1.json").records,doc=load("data/oslo-source-identities-n59c.json");
 const rows=reviewedOslo(base,doc),changed=rows.filter(r=>r.sourceIdentity);
 assert.deepEqual(rows.map(r=>r.id),base.map(r=>r.id));
 assert.equal(changed.length,8);
 assert.equal(changed.filter(r=>r.mic==="MERK").length,5);
 assert.equal(changed.filter(r=>r.mic==="XOAS").length,1);
 assert.equal(changed.filter(r=>r.mic==="XOSL").length,2);
 assert.ok(changed.every(r=>r.priceDate===null));
 assert.throws(()=>reviewedOslo(base,{...doc,records:[...doc.records,doc.records[0]]}));
});
