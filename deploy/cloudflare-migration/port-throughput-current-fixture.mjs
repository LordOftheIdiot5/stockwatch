// Test-only Worker. No routes or deployment configuration.
import {inspectPortArchive} from "./port-throughput-r2.mjs";
import {acceptPortIndexFixture} from "./port-throughput-d1.mjs";
import {retrievePortVersion,retrieveCurrentPort,promotePortFixture,POINTER_KEY} from "./port-throughput-current.mjs";
export default {async fetch(request,env){
  try{
    const {snapshot,operation="stage",variant="base",sha,expectedCurrent=null,approvedAt="2026-12-08T15:10:00.000Z"}=await request.json();
    const bucket=env.FIXTURE,db=env.INDEX;
    const rows=snapshot.series.flatMap(s=>s.history.map(p=>({indicator:{id:"IS.SHP.GOOD.TU"},countryiso3code:s.countryCode,date:p.date.slice(0,4),value:p.value})));
    if(variant==="revision")rows[0].value+=1;
    if(variant==="addition"){const p=rows.find(p=>p.countryiso3code==="WLD"&&p.date==="2024");rows.push({...p,date:"2025"});}
    if(variant==="revision2")rows[0].value+=2;
    const raw=new TextEncoder().encode(JSON.stringify([{pages:1},rows]));
    const checkedAt="2026-12-08T15:09:24.000Z";
    if(operation==="stage"){
      const c=await inspectPortArchive(snapshot,raw,checkedAt);
      const r=await acceptPortIndexFixture(bucket,db,snapshot,raw,{checkedAt,approvedFixtureDigest:c.contentSha256});
      return Response.json({sha:c.contentSha256,indexed:r.indexReadbackVerified});
    }
    if(operation==="version")return Response.json(await retrievePortVersion(bucket,db,sha));
    if(operation==="current")return Response.json(await retrieveCurrentPort(bucket,db));
    if(operation==="corrupt-pointer"){await bucket.put(POINTER_KEY,"{}");return Response.json({done:true});}
    if(operation==="corrupt-version"){const c=await inspectPortArchive(snapshot,raw,checkedAt);const bytes=c.bytes.slice();bytes[0]^=1;await bucket.put(c.objectKey,bytes);return Response.json({done:true});}
    if(operation==="promote"||operation==="race"){
      const opts={candidateSha:sha,expectedCurrent,approvedAt};
      const one=()=>promotePortFixture(bucket,db,opts);
      return Response.json(operation==="race"?await Promise.all([one(),one()]):await one());
    }
    throw Error("invalid-fixture-operation");
  }catch(e){return Response.json({error:e.message},{status:422});}
}};
