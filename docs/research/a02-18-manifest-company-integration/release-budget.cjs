'use strict';
// Pure research budget planner. No network, no deployment verification or authority.
const MAX_BYTES=120000000,MAX_REQUESTS=850,MAX_SECONDS=900,ATTEMPTS=2;
const need=(ok,msg)=>{if(!ok)throw Error(msg)};
const integer=(x,min=0)=>Number.isSafeInteger(x)&&x>=min;
const transient=new Set(['timeout','connection_reset','http_429','http_502','http_503','http_504']);
function plan(assets,exclusions){
 need(Array.isArray(assets)&&assets.length>0&&Array.isArray(exclusions),'invalid inventory');
 const seen=new Set();const validate=p=>{need(typeof p==='string'&&/^[A-Za-z0-9_./-]+$/.test(p)&&!p.split('/').some(x=>!x||x==='.'||x==='..'||x.startsWith('.'))&&!seen.has(p),'unsafe or duplicate path');seen.add(p)};
 let body=0;for(const a of assets){validate(a.path);need(integer(a.bytes),'asset size');body+=a.bytes+1;need(integer(body),'overflow')}for(const p of exclusions)validate(p);
 const maxBody=body*ATTEMPTS,maxRequests=(assets.length+exclusions.length)*ATTEMPTS;
 need(maxBody<=MAX_BYTES&&maxRequests<=MAX_REQUESTS,'global budget exceeded');
 return {maxBody,maxRequests,attempts:ATTEMPTS,deadlineSeconds:MAX_SECONDS,activationAuthorized:false};
}
function retry({reason,attempt,elapsedSeconds,retryAfterSeconds=0,sameImmutableDeployment}){
 return sameImmutableDeployment===true&&transient.has(reason)&&integer(attempt,1)&&attempt<ATTEMPTS&&Number.isFinite(elapsedSeconds)&&elapsedSeconds>=0&&Number.isFinite(retryAfterSeconds)&&retryAfterSeconds>=0&&retryAfterSeconds<=30&&elapsedSeconds+retryAfterSeconds<MAX_SECONDS;
}
const fields=['repositoryId','headSha','workflowId','runId','attempt','jobId','artifactId','artifactSha256','manifestSha256','deploymentId'];
// Structural equality ONLY. The caller must separately authenticate the provider evidence.
function binding(expected,observed){
 if(!expected||!observed||fields.some(k=>!(k in expected)||!(k in observed)||expected[k]!==observed[k]))return false;
 return ['repositoryId','workflowId','runId','attempt','jobId','artifactId'].every(k=>integer(expected[k],1))&&/^[a-f0-9]{40}$/.test(expected.headSha)&&['artifactSha256','manifestSha256'].every(k=>/^[a-f0-9]{64}$/.test(expected[k]))&&typeof expected.deploymentId==='string'&&expected.deploymentId.length>0;
}
module.exports={plan,retry,binding};
