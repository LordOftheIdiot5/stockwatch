import {readFileSync} from "node:fs";
import assert from "node:assert/strict";
import {RECEIPT,expandedTargets} from "./reference.mjs";
const read=p=>JSON.parse(readFileSync(new URL("../../"+p,import.meta.url),"utf8"));
const [a,b]=process.argv.slice(2);
const receipt=readFileSync(a),body=readFileSync(b);
const meta=JSON.parse(receipt);
const objects=new Map([[RECEIPT,receipt],[meta.objectKey,body]]);
const bucket={get:async k=>{
 const raw=objects.get(k);return raw?{size:raw.byteLength,arrayBuffer:async()=>raw.buffer.slice(raw.byteOffset,raw.byteOffset+raw.byteLength)}:null;
}};
const fixed=read("scripts/nasdaq_official_csv_targets.json").records;
const r=await expandedTargets(bucket,fixed,read("data/listing-coverage-v1.json").records,
  read("data/research-targets.json").targets,read("data/research-expansion.json").records,Date.now());
const counts={};for(const x of r.records)counts[x.mic]=(counts[x.mic]||0)+1;
console.log("NASDAQ_REFERENCE_ROLLOUT "+JSON.stringify({status:r.status,fixed:fixed.length,targets:r.records.length,additional:r.records.length-fixed.length,byMic:counts,pricesPublished:0}));
assert.equal(r.status,"verified_reference_projection");
// Pinned verified reference receipt: 265 before six reviewed fixed mappings; four new, two overlaps.
// UIE issuer/exchange exact reference adds one remaining unmapped Nordic listing.
assert.equal(r.records.length,270);
for(const x of fixed)assert.deepEqual(r.records.find(y=>y.listingId===x.listingId),x);
