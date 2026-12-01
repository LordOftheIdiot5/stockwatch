import mapping from "../../scripts/nasdaq_official_csv_targets.json";
import inventory from "../../data/listing-coverage-v1.json";
import references from "../../data/research-targets.json";
import expansion from "../../data/research-expansion.json";
import {expandedTargets} from "../nasdaq-common/reference.mjs";
import {marketOpen,snapshot,mergeCurrent} from "./csv.mjs";
import {script} from "./browser.mjs";
const STATUS="cloud-collector-status";
export async function collect(env,now=Date.now()){
 if(!marketOpen(now))return {status:"outside_market_window"};
 const prior=await env.NASDAQ_CURRENT.get(STATUS,{type:"json"});
 if(prior?.paused)return {status:"paused"};
 const started=Date.now();let response,session,status="browser_error";
 try{
  const target=await expandedTargets(env.REFERENCES,mapping.records,inventory.records,references.targets,expansion.records,now);
  response=await env.BROWSER.script(script,{library:"playwright",timeout:25000,keepAlive:10000});
  session=response.headers.get("cf-browser-session-id");
  if(!response.ok){status="browser_http_"+response.status;throw Error("browser run");}
  const raw=await response.text();if(raw.length>9*1024*1024)throw Error("response bound");
  const body=JSON.parse(raw);
  if(body.success!==true||body.result?.status!=="ok"){
   const reason=body.result?.status;status=["portal_unavailable","reports_not_visible","insufficient_reports","unexpected_navigation","ambiguous_report","unexpected_download","download_stream_unsupported","download_stream_unavailable","download_limit"].includes(reason)?reason:"browser_result_invalid";throw Error("browser result");
  }
  status="csv_validation_failed";
  const checked=Date.now();
  const batch=snapshot(body.result.files,target.records,checked,{allowEmpty:true});
  const previous=await env.NASDAQ_CURRENT.get("current",{type:"json"});
  const value=mergeCurrent(previous,batch,target.records,checked);
  await env.NASDAQ_CURRENT.put("current",JSON.stringify(value),{expirationTtl:172800});
  const result={status:"ok",checkedAt:new Date(checked).toISOString(),elapsedMs:Date.now()-started,...batch.counts,currentListings:value.rows.length,referenceStatus:target.status,targetCount:target.records.length};
  await env.NASDAQ_CURRENT.put(STATUS,JSON.stringify(result));console.log("NASDAQ_CLOUD",JSON.stringify(result));return result;
 }catch{
  const result={status,paused:true,checkedAt:new Date().toISOString(),elapsedMs:Date.now()-started};
  await env.NASDAQ_CURRENT.put(STATUS,JSON.stringify(result));console.log("NASDAQ_CLOUD",JSON.stringify(result));return result;
 }finally{if(session)try{await env.BROWSER.closeSession(session);}catch{}}
}
// Service binding only. No workers.dev, preview URL or custom route.
export default {async fetch(req,env){
 const url=new URL(req.url);
 if(req.method!=="POST"||url.hostname!=="nasdaq.internal"||url.pathname!=="/refresh"||url.search)return new Response("Not found",{status:404});
 const result=await collect(env);
 return Response.json(result);
}};
