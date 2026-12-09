// Test-only isolated runtime. No deploy config or public route.
import {inspectPortArchive} from "./port-throughput-r2.mjs";
import {acceptPortIndexFixture} from "./port-throughput-d1.mjs";
import {isolatedPromotionFixture,FIRST} from "./port-throughput-first-promotion.mjs";
import {POINTER_KEY} from "./port-throughput-current.mjs";
const encoder=new TextEncoder();
const hash=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
export default {async fetch(request,env){
 try{
 const {snapshot,operation}=await request.json(),bucket=env.FIXTURE,db=env.INDEX;
 const rows=snapshot.series.flatMap(s=>s.history.map(p=>({indicator:{id:"IS.SHP.GOOD.TU"},countryiso3code:s.countryCode,date:p.date.slice(0,4),value:p.value})));
 const raw=encoder.encode(JSON.stringify([{pages:1},rows])),candidate=await inspectPortArchive(snapshot,raw,FIRST.indexedAt);
 const key="official-statistics/v2/worldbank-port-traffic/claims/"+FIRST.contentSha+".json";
 const claim=encoder.encode(JSON.stringify({schemaVersion:1,scope:"single-port-version-attempt",contentSha256:FIRST.contentSha,archiveReceiptSha:FIRST.receiptSha,claimedAt:"2026-12-09T02:17:11.000Z",expiresAt:"2026-12-09T02:21:00.000Z",publicPublication:false}));
 const lineage={...FIRST,claimSha:await hash(claim),responseSha:candidate.responseSha256};
 if(operation==="stage"){
  if(candidate.contentSha256!==FIRST.contentSha)throw Error("fixture-content");
  await acceptPortIndexFixture(bucket,db,snapshot,raw,{checkedAt:FIRST.indexedAt,approvedFixtureDigest:candidate.contentSha256});
  await bucket.put(key,claim);return Response.json({staged:true});
 }
 const approval={scope:"first-private-port-pointer",bucket:"stockwatch-private-market-history",databaseId:"9a645cce-930c-4dfa-8db9-c674d9862e3b",contentSha:FIRST.contentSha,claimSha:lineage.claimSha,expectedGeneration:0,pointerWritesAuthorized:1,publicPublication:false,budgetWithinPlan:true,singleWriterVerified:true,privateBindingsVerified:true,independentRecoveryVerified:true,approvedAt:"2026-12-09T02:34:00.000Z",expiresAt:"2026-12-09T03:00:00.000Z"};
 const run=()=>isolatedPromotionFixture(lineage)({enabled:true,bucket,db,approval,clock:()=>"2026-12-09T02:35:00.000Z"});
 if(operation==="race")return Response.json(await Promise.all([run(),run()]));
 if(operation==="promote")return Response.json(await run());
 if(operation==="corrupt"){await bucket.put(key,"{}");return Response.json({done:true});}
 throw Error("invalid-fixture-operation");
 }catch(e){return Response.json({error:e.message},{status:422});}
}};
