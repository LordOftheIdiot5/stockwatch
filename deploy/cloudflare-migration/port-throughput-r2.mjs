// Isolated acceptance adapter only. No production binding, pointer, or publication.
import {archivePlan,objectKeyForDigest} from "./port-throughput-archive-plan.mjs";
const MAX=1500000;
const encoder=new TextEncoder();
async function sha(bytes){
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),x=>x.toString(16).padStart(2,"0")).join("");
}
async function verifyObject(obj,key,expected,digest){
  if(!obj||obj.key!==key||obj.size!==expected.byteLength||obj.size>MAX||!obj.body)throw Error("archive-readback-metadata");
  const reader=obj.body.getReader();
  let size=0;const actual=new Uint8Array(expected.byteLength);
  try{
    for(;;){
      const {done,value}=await reader.read();
      if(done)break;
      if(!(value instanceof Uint8Array)||size+value.byteLength>actual.length)throw Error("archive-readback-limit");
      actual.set(value,size);size+=value.byteLength;
    }
  }finally{try{await reader.cancel();}finally{reader.releaseLock();}}
  if(size!==expected.byteLength||await sha(actual)!==digest||actual.some((v,i)=>v!==expected[i]))throw Error("archive-readback-mismatch");
}
// Input bytes and computed hash are checked; a candidate digest is NOT approval to publish.
// No pointer, D1 mutation, delete, overwrite, or automatic retry.
export async function inspectPortArchive(snapshot,raw,checkedAt){
  if(!(raw instanceof Uint8Array)||!raw.byteLength||raw.byteLength>MAX)throw Error("invalid-source-bytes");
  const responseSha256=await sha(raw);
  const payload=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw));
  const plan=archivePlan(snapshot,payload,{checkedAt,responseSha256});
  if(!plan.content)return {plan,responseSha256,objectKey:null,contentSha256:null,bytes:null};
  const bytes=encoder.encode(plan.content);
  if(!bytes.byteLength||bytes.byteLength>MAX)throw Error("archive-content-limit");
  const contentSha256=await sha(bytes);
  return {plan,responseSha256,objectKey:objectKeyForDigest(contentSha256),contentSha256,bytes};
}
export async function acceptPortArchiveFixture(bucket,snapshot,raw,{checkedAt,approvedFixtureDigest}={}){
  const c=await inspectPortArchive(snapshot,raw,checkedAt);
  const receipt={scope:"isolated-r2-fixture-only",sourceChange:c.plan.sourceChange,responseSha256:c.responseSha256,responseDigestVerified:true,publicPublication:false,productionWrites:0,d1Writes:0,objectKey:c.objectKey,contentSha256:c.contentSha256};
  if(!c.bytes)return {...receipt,status:c.plan.decision,readbackVerified:false,fixturePutAttempts:0,fixtureObjectsCreated:0};
  if(c.contentSha256!==approvedFixtureDigest)throw Error("fixture-digest-not-approved");
  if(!bucket||typeof bucket.get!=="function"||typeof bucket.put!=="function")throw Error("fixture-bucket-required");
  const verify=async obj=>verifyObject(obj,c.objectKey,c.bytes,c.contentSha256);
  const existing=await bucket.get(c.objectKey);
  if(existing!==null){
    await verify(existing);
    return {...receipt,status:"already-present",readbackVerified:true,fixturePutAttempts:0,fixtureObjectsCreated:0,bytes:c.bytes.byteLength,observations:c.plan.index.observations};
  }
  const created=await bucket.put(c.objectKey,c.bytes,{onlyIf:new Headers({"If-None-Match":"*"}),httpMetadata:{contentType:"application/json"},customMetadata:{dataset:"worldbank-port-traffic",publicpublication:"false",sha256:c.contentSha256}});
  // A concurrent create returning null must be verified, never overwritten.
  await verify(await bucket.get(c.objectKey));
  return {...receipt,status:created===null?"concurrent-existing":"created",readbackVerified:true,fixturePutAttempts:1,fixtureObjectsCreated:created===null?0:1,bytes:c.bytes.byteLength,observations:c.plan.index.observations};
}
