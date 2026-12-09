import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {loadPortDashboardCandidate} from "./port-throughput-dashboard-client.mjs";
const staticData=JSON.parse(readFileSync(new URL("../../data/shipping-ports.json",import.meta.url),"utf8"));
const now=Date.parse("2026-12-09T02:10:00Z"),stamp="2026-12-09T01:17:00.000Z";
function current(){const d=structuredClone(staticData);d.generated=stamp;d.source.lastSuccessAt=stamp;for(const s of d.series)s.observedAt=stamp;return d;}
const response=(d,mode="verified-archive")=>new Response(JSON.stringify(d),{headers:{"content-type":"application/json","x-nordl-data-mode":mode}});
const run=fetcher=>loadPortDashboardCandidate({enabled:true,staticData,fetcher,now});
test("default disabled, no API request",async()=>{const r=await loadPortDashboardCandidate({staticData,fetcher:()=>assert.fail("unexpected request")});assert.equal(r.data,staticData);assert.equal(r.reason,"disabled");});
test("fixed anonymous endpoint preserves coverage and dates",async()=>{const r=await run(async(path,opts)=>{assert.equal(path,"/api/research/port-throughput");assert.equal(opts.credentials,"omit");assert.equal(opts.redirect,"error");return response(current());});assert.equal(r.mode,"verified-archive");assert.equal(r.data.source.observations,225);assert.equal(r.data.source.lastSuccessAt,stamp);});
test("HTTP, invalid JSON, server fallback, oversized and network failures retain static object",async()=>{for(const fetcher of [async()=>new Response("",{status:404}),async()=>new Response("{",{headers:{"content-type":"application/json","x-nordl-data-mode":"verified-archive"}}),async()=>response(current(),"static-fallback"),async()=>new Response("x".repeat(131073),{headers:{"content-type":"application/json","x-nordl-data-mode":"verified-archive"}}),async()=>{throw Error("network");}])assert.equal((await run(fetcher)).data,staticData);});
test("coverage, changed rights, older acquisition, future acquisition and inconsistent totals rejected",async()=>{for(const mutate of [d=>{const s=d.series.pop();d.source.observations-=s.history.length;d.source.series--;},d=>d.series[0].license="unknown",d=>d.source.lastSuccessAt="2026-12-01T00:00:00Z",d=>d.source.lastSuccessAt="2026-12-10T00:00:00Z",d=>d.source.observations--,d=>d.series[0].value++]){const d=current();mutate(d);assert.equal((await run(async()=>response(d))).data,staticData);}});
test("unresolved transport bounded and aborted",async()=>{let signal;const r=await loadPortDashboardCandidate({enabled:true,staticData,now,timeoutMs:10,fetcher:(_p,o)=>{signal=o.signal;return new Promise(()=>{});}});assert.equal(r.data,staticData);assert.equal(signal.aborted,true);});
test("invalid baseline blocks request",async()=>{const r=await loadPortDashboardCandidate({enabled:true,staticData:null,now,fetcher:()=>assert.fail("unexpected request")});assert.equal(r.reason,"baseline-unverified");});
