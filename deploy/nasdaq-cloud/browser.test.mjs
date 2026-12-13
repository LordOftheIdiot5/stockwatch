import test from "node:test";
import assert from "node:assert/strict";
import {runBrowser,script} from "./browser.mjs";
import {permit,browserFailure,REVISION,NETWORK} from "./browser-policy.mjs";
const portal="https://tradereports.nasdaq.com/shares/trade-reports/post-trade";
const names=Array.from({length:6},(_,i)=>"NordicEquity-posttrade-2026-12-01T132"+i);
function page({code=200,fail=null}={}){
 let opts;const p={goto:async(u,o)=>{opts=o;assert.equal(u,portal);if(fail==="navigation")throw Object.assign(Error("PRIVATE timeout"),{name:"TimeoutError"});return {status:()=>code};},url:()=>portal,getByText:q=>typeof q==="string"?{count:async()=>1,isVisible:async()=>true,click:async()=>{if(fail==="click")throw new TypeError("PRIVATE");}}:{first:()=>({waitFor:async()=>{if(fail==="list")throw Error("timeout PRIVATE");}}),allTextContents:async()=>names},waitForEvent:async()=>{if(fail==="event")throw Error("timeout PRIVATE");return {suggestedFilename:()=>names[0]+".csv",url:()=>portal,createReadStream:async()=>{throw Error("unsupported PRIVATE")}}}};
 return {p,getOpts:()=>opts};
}
test("navigation commit and structured timeout",async()=>{const {p,getOpts}=page({fail:"navigation"});assert.deepEqual(await runBrowser({page:p}),{status:"navigation_timeout",stage:"navigation",completed:0,network:"request_not_seen"});assert.equal(getOpts().waitUntil,"commit");assert.equal(getOpts().timeout,35000);});
test("stop on portal denial or unavailable list",async()=>{const a=await runBrowser({page:page({code:403}).p});assert.equal(a.httpStatus,403);assert.equal(a.status,"portal_unavailable");const b=await runBrowser({page:page({fail:"list"}).p});assert.equal(b.status,"report_list_timeout");});
test("classify download and stream errors without raw messages",async()=>{for(const [fail,status] of [["event","download_event_timeout"],["click","download_event_type_error"],[null,"download_stream_unsupported"]]){const r=await runBrowser({page:page({fail}).p});assert.equal(r.status,status);assert.doesNotMatch(JSON.stringify(r),/PRIVATE/);}});
test("one corrected-version retry only for diagnosed v2 navigation timeout",()=>{
 const prior={paused:true,revision:"browser-422-v2",status:"navigation_timeout",stage:"navigation",completed:0};
 assert.equal(permit(prior),true);
 assert.equal(permit({paused:false}),true);
 for(const r of [{...prior,revision:REVISION},{...prior,stage:"report_list"},{...prior,completed:1},
  {...prior,portalHttp:403},{...prior,portalHttp:429},{...prior,status:"portal_unavailable"},
  {...prior,status:"corrected_version_trial"},{...prior,status:"browser_http_429"},
  {paused:true,status:"browser_http_422"}])assert.equal(permit(r),false);
});
test("safe error code and category",()=>{assert.deepEqual(browserFailure({errors:[{code:2000,message:"Navigation timeout PRIVATE"}]},422),{status:"browser_http_422",browserErrorCode:2000,errorKind:"timeout"});assert.deepEqual(browserFailure({result:{status:"portal_unavailable",stage:"navigation",httpStatus:403,completed:0}},200),{status:"portal_unavailable",stage:"navigation",completed:0,portalHttp:403});});
test("script remains standalone function",()=>{assert.equal(typeof script,"string");assert.match(script,/async function runBrowser/);});

// v4 canary (13 Dec 2026): one attempt after the v3 timeout, only when the
// Worker's own HEAD probe for that exact pause reached the portal.
const v3={paused:true,revision:"navigation-timeout-v3",status:"navigation_timeout",stage:"navigation",completed:0,checkedAt:"2026-12-02T08:02:48.474Z"};
const reachable={schemaVersion:1,status:"http_reachable",httpStatus:200,priorCheckedAt:v3.checkedAt,checkedAt:"2026-12-08T08:02:11.528Z",scope:"worker_http_connectivity_only",method:"HEAD"};
test("v4 canary only after v3 timeout with a matching reachable probe",()=>{
 assert.equal(REVISION,"navigation-network-v4");
 assert.equal(permit(v3,reachable),true);
 for(const c of [null,undefined,{...reachable,status:"access_denied",httpStatus:403},{...reachable,status:"rate_limited",httpStatus:429},
  {...reachable,status:"started",httpStatus:undefined},{...reachable,status:"timeout"},{...reachable,priorCheckedAt:"2026-12-01T00:00:00Z"},{...reachable,httpStatus:302}])
  assert.equal(permit(v3,c),false);
 // The v4 attempt itself, an interrupted v4 trial, denials or later stages never repeat.
 for(const p of [{...v3,revision:REVISION},{...v3,revision:REVISION,status:"corrected_version_trial"},{...v3,status:"corrected_version_trial"},
  {...v3,portalHttp:403},{...v3,stage:"report_list"},{...v3,completed:1},{...v3,checkedAt:undefined}])
  assert.equal(permit(p,reachable),false);
});
function events(emit){
 const h={};
 const req=(url=portal)=>({url:()=>url,isNavigationRequest:()=>true});
 const p={on:(e,f)=>{h[e]=f;},url:()=>portal,goto:async()=>{emit(h,req);throw Object.assign(Error("PRIVATE net::ERR detail"),{name:"TimeoutError"});}};
 return p;
}
test("navigation timeout reports only an allow-listed network category",async()=>{
 const cases=[
  [(h,req)=>{},"request_not_seen"],
  [(h,req)=>{h.request(req());},"request_pending"],
  [(h,req)=>{const r=req();h.request(r);h.requestfailed({...r,failure:()=>({errorText:"net::ERR_CONNECTION_RESET"})});},"failed_connection"],
  [(h,req)=>{const r=req();h.request(r);h.requestfailed({...r,failure:()=>({errorText:"net::ERR_NAME_NOT_RESOLVED"})});},"failed_dns"],
  [(h,req)=>{const r=req();h.request(r);h.requestfailed({...r,failure:()=>({errorText:"net::ERR_SSL_PROTOCOL_ERROR"})});},"failed_tls"],
  [(h,req)=>{const r=req();h.request(r);h.response({request:()=>r});},"response_received"],
  [(h,req)=>{h.request(req("https://tradereports.nasdaq.com/other"));},"request_not_seen"],
 ];
 for(const [emit,network] of cases){
  const r=await runBrowser({page:events(emit)});
  assert.deepEqual(r,{status:"navigation_timeout",stage:"navigation",completed:0,network});
  assert.ok(NETWORK.includes(r.network));assert.doesNotMatch(JSON.stringify(r),/PRIVATE|ERR_/);
 }
});
test("collector receipt keeps only allow-listed network categories",()=>{
 assert.equal(browserFailure({success:true,result:{status:"navigation_timeout",stage:"navigation",completed:0,network:"failed_connection"}},200).network,"failed_connection");
 assert.equal(browserFailure({success:true,result:{status:"navigation_timeout",stage:"navigation",completed:0,network:"net::ERR_PRIVATE https://x"}},200).network,undefined);
});
