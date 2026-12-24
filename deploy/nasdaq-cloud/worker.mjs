import mapping from "../../scripts/nasdaq_official_csv_targets.json";
import inventory from "../../data/listing-coverage-v1.json";
import references from "../../data/research-targets.json";
import expansion from "../../data/research-expansion.json";
import {expandedTargets} from "../nasdaq-common/reference.mjs";
import {marketOpen,snapshot,mergeCurrent} from "./csv.mjs";
import {script} from "./browser.mjs";
import {REVISION,permit,browserFailure} from "./browser-policy.mjs";
import {connectivityProbe,PROBE_KEY} from "./connectivity.mjs";
const STATUS="cloud-collector-status";
export async function collect(env,now=Date.now()){
 if(!marketOpen(now))return {status:"outside_market_window"};
 const prior=await env.NASDAQ_CURRENT.get(STATUS,{type:"json"});
 let connectivity=null;
 if(prior?.paused){try{connectivity=await env.NASDAQ_CURRENT.get(PROBE_KEY,{type:"json"});}catch{connectivity=null;}}
 if(!permit(prior,connectivity)){
  try{await connectivityProbe(env,prior);}catch{console.log("NASDAQ_CONNECTIVITY receipt_unavailable");}
  return {status:"paused"};
 }
 const started=Date.now();let response,session,detail={status:"browser_error"},browserMs=null;
 const receipt=()=>({revision:REVISION,checkedAt:new Date().toISOString(),elapsedMs:Date.now()-started,...(browserMs===null?{}:{browserMs})});
 try{
  // Claim the single corrected-version trial before contacting the portal.
  // This is an operational receipt, not a quote snapshot.
  if(prior?.paused)await env.NASDAQ_CURRENT.put(STATUS,JSON.stringify({status:"corrected_version_trial",paused:true,...receipt()}));
  const target=await expandedTargets(env.REFERENCES,mapping.records,inventory.records,references.targets,expansion.records,now);
  response=await env.BROWSER.script(script,{library:"playwright",timeout:85000,keepAlive:10000});
  session=response.headers.get("cf-browser-session-id");
  const used=response.headers.get("X-Browser-Ms-Used");
  if(used!==null&&/^\d+$/.test(used))browserMs=Number(used);
  const raw=await response.text();if(raw.length>9*1024*1024){detail={status:"browser_response_limit"};throw Error("response bound");}
  let body;try{body=JSON.parse(raw);}catch{detail={status:"browser_http_"+response.status,errorKind:"non_json"};throw Error("response JSON");}
  if(!response.ok||body.success!==true||body.result?.status!=="ok"){
   detail=browserFailure(body,response.status);throw Error("browser result");
  }
  detail={status:"csv_validation_failed"};
  const checked=Date.now();
  const batch=snapshot(body.result.files,target.records,checked,{allowEmpty:true});
  const previous=await env.NASDAQ_CURRENT.get("current",{type:"json"});
  const value=mergeCurrent(previous,batch,target.records,checked);
  detail={status:"snapshot_write_failed"};
  await env.NASDAQ_CURRENT.put("current",JSON.stringify(value),{expirationTtl:172800});
  const result={status:"ok",...receipt(),...batch.counts,currentListings:value.rows.length,referenceStatus:target.status,targetCount:target.records.length};
  await env.NASDAQ_CURRENT.put(STATUS,JSON.stringify(result));console.log("NASDAQ_CLOUD",JSON.stringify(result));return result;
 }catch{
  const result={...detail,paused:true,...receipt()};
  try{await env.NASDAQ_CURRENT.put(STATUS,JSON.stringify(result));}catch{console.log("NASDAQ_CLOUD status_write_failed");}
  console.log("NASDAQ_CLOUD",JSON.stringify(result));return result;
 }finally{if(session)try{await env.BROWSER.closeSession(session);}catch{}}
}
export default {async fetch(req,env){
 const url=new URL(req.url);
 if(req.method!=="POST"||url.hostname!=="nasdaq.internal"||url.pathname!=="/refresh"||url.search)return new Response("Not found",{status:404});
 return Response.json(await collect(env));
}};
