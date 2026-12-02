import test from "node:test";
import assert from "node:assert/strict";
import {runBrowser,script} from "./browser.mjs";
import {permit,browserFailure,REVISION} from "./browser-policy.mjs";
const portal="https://tradereports.nasdaq.com/shares/trade-reports/post-trade";
const names=Array.from({length:6},(_,i)=>"NordicEquity-posttrade-2026-12-01T132"+i);
function page({code=200,fail=null}={}){
 let opts;const p={goto:async(u,o)=>{opts=o;assert.equal(u,portal);if(fail==="navigation")throw Object.assign(Error("PRIVATE timeout"),{name:"TimeoutError"});return {status:()=>code};},url:()=>portal,getByText:q=>typeof q==="string"?{count:async()=>1,isVisible:async()=>true,click:async()=>{if(fail==="click")throw new TypeError("PRIVATE");}}:{first:()=>({waitFor:async()=>{if(fail==="list")throw Error("timeout PRIVATE");}}),allTextContents:async()=>names},waitForEvent:async()=>{if(fail==="event")throw Error("timeout PRIVATE");return {suggestedFilename:()=>names[0]+".csv",url:()=>portal,createReadStream:async()=>{throw Error("unsupported PRIVATE")}}}};
 return {p,getOpts:()=>opts};
}
test("navigation commit and structured timeout",async()=>{const {p,getOpts}=page({fail:"navigation"});assert.deepEqual(await runBrowser({page:p}),{status:"navigation_timeout",stage:"navigation",completed:0});assert.equal(getOpts().waitUntil,"commit");assert.equal(getOpts().timeout,35000);});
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
