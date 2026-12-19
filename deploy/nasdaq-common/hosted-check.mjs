import {readFileSync} from "node:fs";
import {RECEIPT,expandedTargets} from "./reference.mjs";
import {snapshot,marketOpen} from "../nasdaq-cloud/csv.mjs";
const read=p=>JSON.parse(readFileSync(new URL("../../"+p,import.meta.url),"utf8"));
const [a,b,c]=process.argv.slice(2);
try{
 const receipt=readFileSync(a),body=readFileSync(b),meta=JSON.parse(receipt);
 const objects=new Map([[RECEIPT,receipt],[meta.objectKey,body]]);
 const bucket={get:async k=>{const raw=objects.get(k);return raw?{size:raw.byteLength,arrayBuffer:async()=>raw.buffer.slice(raw.byteOffset,raw.byteOffset+raw.byteLength)}:null;}};
 const now=Date.now();
 if(!marketOpen(now))throw Error("outside market window");
 const t=await expandedTargets(bucket,read("scripts/nasdaq_official_csv_targets.json").records,
  read("data/listing-coverage-v1.json").records,read("data/research-targets.json").targets,
  read("data/research-expansion.json").records,now);
 if(t.status!=="verified_reference_projection"||t.records.length<225)throw Error("reference unavailable");
 const result=snapshot(JSON.parse(readFileSync(c,"utf8")),t.records,now);
 console.log("HOSTED_NASDAQ_RESULT "+JSON.stringify({targets:t.records.length,...result.counts,publicPricesPublished:0}));
}catch(e){console.log("HOSTED_NASDAQ_VALIDATION_FAILED "+e.name);process.exitCode=1;}
