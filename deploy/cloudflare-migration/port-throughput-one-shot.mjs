// Persistent, immutable per-content claim in existing private R2. Never delete or reset automatically.
export async function claimPortOnce(bucket,approval,writeApproval,clock,gate,execute){
 gate(approval,writeApproval,clock());
 if(writeApproval.oneShotClaimAuthorized!==true)throw Error("one-shot-claim-not-approved");
 const digest=approval.contentSha256;
 if(!/^[a-f0-9]{64}$/.test(digest))throw Error("invalid-claim-digest");
 const key="official-statistics/v2/worldbank-port-traffic/claims/"+digest+".json";
 const claimedAt=clock();
 const bytes=new TextEncoder().encode(JSON.stringify({schemaVersion:1,scope:"single-port-version-attempt",contentSha256:digest,archiveReceiptSha:approval.archiveReceiptSha,claimedAt,expiresAt:approval.expiresAt,publicPublication:false}));
 gate(approval,writeApproval,claimedAt);
 const result=await bucket.put(key,bytes,{onlyIf:new Headers({"If-None-Match":"*"}),httpMetadata:{contentType:"application/json"},customMetadata:{scope:"one-shot-claim",sha256:digest}});
 if(result===null)return {status:"claim-already-exists-review-required",claimObjectsCreated:0,claimPutAttempts:1,productionWrites:0,publicPublication:false,pointerWrites:0};
 if(result?.key!==key)throw Error("claim-put-unverified");
 const check=await bucket.get(key);
 if(!check||check.size!==bytes.length)throw Error("claim-readback-mismatch");
 const actual=new Uint8Array(await check.arrayBuffer());
 if(actual.length!==bytes.length||actual.some((v,i)=>v!==bytes[i]))throw Error("claim-readback-mismatch");
 gate(approval,writeApproval,clock());
 // If execution fails, the claim survives; caller must inspect both resources.
 const receipt=await execute();
 return {status:"canary-complete",...receipt,claimObjectsCreated:1,claimPutAttempts:1,productionWrites:receipt.productionWrites+1};
}
