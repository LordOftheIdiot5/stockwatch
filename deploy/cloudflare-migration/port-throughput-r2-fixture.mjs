// Only used by the local Miniflare test runner, no deployment configuration.
import {inspectPortArchive,acceptPortArchiveFixture} from "./port-throughput-r2.mjs";
export default {async fetch(request,env){
  try{
    const {snapshot,operation="normal"}=await request.json();
    const rows=snapshot.series.flatMap(s=>s.history.map(p=>({indicator:{id:"IS.SHP.GOOD.TU"},countryiso3code:s.countryCode,date:p.date.slice(0,4),value:p.value})));
    if(operation==="missing")rows.shift();
    if(operation==="revision")rows[0].value+=1;
    const raw=new TextEncoder().encode(JSON.stringify([{pages:1},rows]));
    const checkedAt="2026-12-08T15:09:24.000Z";
    const c=await inspectPortArchive(snapshot,raw,checkedAt);
    const opts={checkedAt,approvedFixtureDigest:operation==="wrong-digest"?"0".repeat(64):c.contentSha256};
    if(operation==="corrupt"){
      const bytes=c.bytes.slice();bytes[0]^=1;
      await env.FIXTURE.put(c.objectKey,bytes);
    }
    const before=(await env.FIXTURE.list()).objects.length;
    const result=operation==="race"?await Promise.all([acceptPortArchiveFixture(env.FIXTURE,snapshot,raw,opts),acceptPortArchiveFixture(env.FIXTURE,snapshot,raw,opts)]):await acceptPortArchiveFixture(env.FIXTURE,snapshot,raw,opts);
    const after=(await env.FIXTURE.list()).objects.length;
    return Response.json({result,before,after});
  }catch(e){return Response.json({error:e.message},{status:422});}
}};
