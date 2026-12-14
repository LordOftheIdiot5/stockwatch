import {readFileSync} from "node:fs";
import assert from "node:assert/strict";
import {POINTER,expandedTargets} from "./reference.mjs";
const read=p=>JSON.parse(readFileSync(new URL("../../"+p,import.meta.url),"utf8"));
// The current pointer, the receipt it names and the reference object, served
// under their real keys so expandedTargets follows the production path
// (pointer first). The pinned fallback receipt is deliberately absent: a
// pass means the CURRENT reference verified, not the old one.
const [p,a,b]=process.argv.slice(2);
const pointer=readFileSync(p),receipt=readFileSync(a),body=readFileSync(b);
const ref=JSON.parse(pointer),meta=JSON.parse(receipt);
const objects=new Map([[POINTER,pointer],[ref.receiptKey,receipt],[meta.objectKey,body]]);
const bucket={get:async k=>{
 const raw=objects.get(k);return raw?{size:raw.byteLength,arrayBuffer:async()=>raw.buffer.slice(raw.byteOffset,raw.byteOffset+raw.byteLength)}:null;
}};
const fixed=read("scripts/nasdaq_official_csv_targets.json").records;
const r=await expandedTargets(bucket,fixed,read("data/listing-coverage-v1.json").records,
  read("data/research-targets.json").targets,read("data/research-expansion.json").records,Date.now());
const counts={};for(const x of r.records)counts[x.mic]=(counts[x.mic]||0)+1;
console.log("NASDAQ_REFERENCE_ROLLOUT "+JSON.stringify({status:r.status,sourceDate:meta.sourceDate,fixed:fixed.length,targets:r.records.length,additional:r.records.length-fixed.length,byMic:counts,pricesPublished:0}));
assert.equal(r.status,"verified_reference_projection");
// Counts follow the weekly reference, so check invariants instead of the
// pinned receipt's 270: every fixed mapping is kept unchanged, the current
// reference adds listings, and nothing exceeds the reviewed bound.
assert.ok(r.records.length>fixed.length,"current reference adds no listings");
assert.ok(r.records.length<=fixed.length+335,"reference scope bound");
for(const x of fixed)assert.deepEqual(r.records.find(y=>y.listingId===x.listingId),x);
