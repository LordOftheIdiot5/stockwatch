// Synthetic test receipt only; never used by a production entrypoint.
import {createHash} from "node:crypto";
import {archiveIndexPlan} from "../../scripts/nordl-archive-index-cf01.mjs";
import {TARGET} from "./port-throughput-canary-preflight.mjs";
export function makeStorageFixture(proposal){
const at="2026-12-09T00:10:00.000Z",checked="2026-12-08T23:50:00.000Z";
const obs="eurostat-roro usda-grain-indices worldbank-port-traffic unctad-connectivity official-energy-macro official-fx-macro entsoe-open twse-taiex tpex-tpex twse-formosa esma-identity".split(" ");
const stat="housing-n77 housing-norway-n77 housing-uk-h93-compact housing-sweden-n79 housing-denmark-n80 housing-netherlands-n85 housing-history-h109 housing-finland-h110 housing-mortgage-h113 housing-mortgage-h114 housing-geography-n77 materials-n77 mineral-facility-summary-n78 mineral-geography-n82".split(" ");
const doc={schemaVersion:1,scope:"private_archive_verification_metadata",publicPublication:false,runId:"1",attempt:"1",revision:"a".repeat(40),checkedAt:checked,datasets:[...obs.map(dataset=>({dataset,status:"created",bytes:1,readbackVerified:true})),...stat.map(dataset=>({dataset,status:"already_present",bytes:1,readbackVerified:true,sha256:"b".repeat(64)})),{dataset:"scanner-observations",status:"permission_pending",readbackVerified:false}],verifiedObjects:25,verifiedBytes:25,createdObjects:11,reusedObjects:14,scannerRetentionStatuses:["permission_pending"]};
const bytes=new TextEncoder().encode(JSON.stringify(doc));const sha=createHash("sha256").update(bytes).digest("hex"),key="archive-verification/v1/2026-12-08/"+sha+".json";
const plan=archiveIndexPlan(key,bytes);
const approval={scope:"single-port-version-preflight",...TARGET,contentSha256:proposal.contentSha256,budgetReviewedAt:"2026-12-09T00:00:00.000Z",expiresAt:"2026-12-09T00:30:00.000Z",budgetWithinPlan:true,privateBucketVerified:true,retentionVerified:true,singleWriterVerified:true,archiveReceiptCheckedAt:checked,archiveReceiptSha:sha};
const writeApproval={scope:"single-port-version-storage-write",bucket:TARGET.bucket,databaseId:TARGET.databaseId,contentSha256:proposal.contentSha256,archiveReceiptSha:sha,expiresAt:approval.expiresAt,bindingInventoryVerified:true};

return {at,checked,doc,bytes,sha,key,plan,approval,writeApproval};
}
