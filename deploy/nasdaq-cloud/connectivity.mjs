// Bounded HTTP metadata diagnostic for the exact v3 pause; no Browser Run or downloads.
// KV is eventually consistent, not a distributed lock. Existing watchdog is the intended caller.
export const PROBE_KEY="cloud-collector-connectivity-v1";
const PORTAL="https://tradereports.nasdaq.com/shares/trade-reports/post-trade";
export function diagnosedPause(prior){
 return prior?.paused===true&&prior.revision==="navigation-timeout-v3"&&prior.status==="navigation_timeout"&&prior.stage==="navigation"&&prior.completed===0&&prior.portalHttp===undefined&&typeof prior.checkedAt==="string"&&Number.isFinite(Date.parse(prior.checkedAt));
}
export async function connectivityProbe(env,prior,{request=fetch,clock=Date.now}={}){
 if(!diagnosedPause(prior))return {status:"not_applicable"};
 const kv=env.NASDAQ_CURRENT;
 const existing=await kv.get(PROBE_KEY,{type:"json"});
 if(existing!==null&&existing!==undefined)return {status:"already_recorded"};
 const started=clock(),base={schemaVersion:1,priorCheckedAt:prior.checkedAt,checkedAt:new Date(started).toISOString(),method:"HEAD",scope:"worker_http_connectivity_only"};
 await kv.put(PROBE_KEY,JSON.stringify({...base,status:"started"}));
 let result;
 try{
  const response=await request(PORTAL,{method:"HEAD",redirect:"manual",signal:AbortSignal.timeout(12000),headers:{"Accept":"text/html"}});
  const httpStatus=response.status;
  result={...base,status:httpStatus===200?"http_reachable":httpStatus>=300&&httpStatus<400?"redirect_not_followed":httpStatus===403||httpStatus===401?"access_denied":httpStatus===429?"rate_limited":"http_unavailable",httpStatus,elapsedMs:Math.max(0,clock()-started)};
 }catch(e){
  result={...base,status:e?.name==="TimeoutError"||e?.name==="AbortError"?"timeout":"request_failed",elapsedMs:Math.max(0,clock()-started)};
 }
 await kv.put(PROBE_KEY,JSON.stringify(result));
 console.log("NASDAQ_CONNECTIVITY",JSON.stringify(result));
 return result;
}
