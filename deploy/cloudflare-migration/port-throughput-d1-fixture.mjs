// Test-only Worker, bindings provided by isolated Miniflare.
import {inspectPortArchive} from "./port-throughput-r2.mjs";
import {acceptPortIndexFixture} from "./port-throughput-d1.mjs";
export default {async fetch(request,env){
  try{
    const {snapshot,operation="normal"}=await request.json();
    const rows=snapshot.series.flatMap(s=>s.history.map(p=>({indicator:{id:"IS.SHP.GOOD.TU"},countryiso3code:s.countryCode,date:p.date.slice(0,4),value:p.value})));
    if(operation==="missing")rows.shift();
    if(["revision","orphan","recover"].includes(operation))rows[0].value+=1;
    const raw=new TextEncoder().encode(JSON.stringify([{pages:1},rows]));
    const checkedAt=operation==="later"?"2026-12-09T15:09:24.000Z":"2026-12-08T15:09:24.000Z";
    const c=await inspectPortArchive(snapshot,raw,checkedAt), opts={checkedAt,approvedFixtureDigest:c.contentSha256};
    if(operation==="corrupt-r2"){
      const bytes=c.bytes.slice();bytes[0]^=1;await env.FIXTURE.put(c.objectKey,bytes);
    }
    if(operation==="corrupt-d1")await env.INDEX.prepare("UPDATE nordl_port_archive_versions_v2 SET observations=observations-1 WHERE content_sha=?").bind(c.contentSha256).run();
    const count=async()=>({r2:(await env.FIXTURE.list()).objects.length,d1:(await env.INDEX.prepare("SELECT count(*) AS n FROM nordl_port_archive_versions_v2").first()).n});
    const before=await count();
    const one=()=>acceptPortIndexFixture(env.FIXTURE,operation==="orphan"?null:env.INDEX,snapshot,raw,opts);
    const result=operation==="race"?await Promise.all([one(),one()]):await one();
    return Response.json({before,after:await count(),result});
  }catch(e){return Response.json({error:e.message},{status:422});}
}};
