import test from "node:test";
import assert from "node:assert/strict";
import {connectivityProbe,diagnosedPause,PROBE_KEY} from "./connectivity.mjs";
const prior={paused:true,revision:"navigation-timeout-v3",status:"navigation_timeout",stage:"navigation",completed:0,checkedAt:"2026-12-02T08:02:48.474Z"};
function mock(){const map=new Map();return {map,NASDAQ_CURRENT:{get:async k=>map.get(k)??null,put:async(k,v)=>map.set(k,JSON.parse(v))}}}
const now=()=>Date.parse("2026-12-07T18:20:00Z");
test("one bounded metadata request and no repeat, no collector state change",async()=>{
 const e=mock();let calls=0;
 const request=async(u,o)=>{calls++;assert.equal(u,"https://tradereports.nasdaq.com/shares/trade-reports/post-trade");assert.equal(o.method,"HEAD");assert.equal(o.redirect,"manual");assert.ok(o.signal);assert.equal(e.map.get(PROBE_KEY).status,"started");return {status:200}};
 const r=await connectivityProbe(e,prior,{request,clock:now});assert.equal(r.status,"http_reachable");
 assert.equal((await connectivityProbe(e,prior,{request,clock:now})).status,"already_recorded");assert.equal(calls,1);assert.deepEqual([...e.map.keys()],[PROBE_KEY]);
});
test("no diagnostic for denial, quota, wrong version, later stage or success",async()=>{
 for(const r of [{...prior,portalHttp:403},{...prior,portalHttp:429},{...prior,revision:"browser-422-v2"},{...prior,stage:"report_list"},{...prior,completed:1},{...prior,paused:false},{...prior,status:"corrected_version_trial"},{...prior,checkedAt:"invalid"}]){
  assert.equal(diagnosedPause(r),false);const e=mock();assert.equal((await connectivityProbe(e,r,{request:async()=>assert.fail("no request"),clock:now})).status,"not_applicable");assert.equal(e.map.size,0);
 }
});
test("redirects, denials, rate limit, timeout remain terminal diagnostics",async()=>{
 for(const [code,status] of [[302,"redirect_not_followed"],[403,"access_denied"],[429,"rate_limited"],[503,"http_unavailable"]]){
  const e=mock();assert.equal((await connectivityProbe(e,prior,{request:async()=>({status:code}),clock:now})).status,status);
 }
 const e=mock();const r=await connectivityProbe(e,prior,{request:async()=>{throw Object.assign(Error("PRIVATE"),{name:"TimeoutError"})},clock:now});assert.equal(r.status,"timeout");assert.doesNotMatch(JSON.stringify(r),/PRIVATE/);
});
test("interrupted or unavailable receipt never contacts source",async()=>{
 const e=mock();e.map.set(PROBE_KEY,{status:"started"});assert.equal((await connectivityProbe(e,prior,{request:async()=>assert.fail("no request"),clock:now})).status,"already_recorded");
 const f=mock();f.NASDAQ_CURRENT.put=async()=>{throw Error("KV")};await assert.rejects(connectivityProbe(f,prior,{request:async()=>assert.fail("no request"),clock:now}));
});
