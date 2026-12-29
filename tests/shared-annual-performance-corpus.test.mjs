import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {compareAnnualOperatingPerformance} from "../scripts/shared-annual-performance.mjs";
test("BRREG operating comparison retains frozen 25-issuer disposition",()=>{
 const read=p=>readFileSync(new URL("../"+p,import.meta.url));
 const index=JSON.parse(read("docs/research/snapshots/brreg-2026-12-09-index.json"));
 const counts={total:0,comparable:0,revenueOnly:0,blocked:0,reasons:{}};
 const ids=new Set();
 for(const b of index.batches){
  const raw=read(b.path);
  assert.equal(createHash("sha1").update("blob "+raw.length+"\0").update(raw).digest("hex"),b.blob);
  for(const issuer of JSON.parse(raw).issuers){
   assert.ok(!ids.has(issuer.orgnr));ids.add(issuer.orgnr);
   const accounts=issuer.accounts.filter(a=>a.scope==="KONSERN").sort((a,b)=>a.end.localeCompare(b.end));
   assert.ok(accounts.length>=2);counts.total++;
   const result=compareAnnualOperatingPerformance(accounts.at(-2),accounts.at(-1));
   if(result.status==="comparable-reported"){counts.comparable++;assert.equal(result.sourceRecords[0].orgnr,issuer.orgnr);assert.equal(result.sourceRecords[1].orgnr,issuer.orgnr)}
   else if(result.status==="revenue-only")counts.revenueOnly++;
   else{counts.blocked++;counts.reasons[result.reason]=(counts.reasons[result.reason]??0)+1}
  }
 }
 assert.deepEqual(counts,{total:25,comparable:22,revenueOnly:0,blocked:3,reasons:{"currency-mismatch":1,"accounting-standard-mismatch":1,"missing-or-nonpositive-revenue":1}});
 console.log("BRREG_OPERATING_COMPARISON",JSON.stringify(counts));
});
