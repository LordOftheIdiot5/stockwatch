// Native Workerd test harness only. Never deploy this request handler.
import {executePortStorageCanary} from "./port-throughput-storage-executor.mjs";
export default {async fetch(request,env){
 try{
  const {snapshot,approval,writeApproval,at}=await request.json();
  const rows=snapshot.series.flatMap(s=>s.history.map(p=>({indicator:{id:"IS.SHP.GOOD.TU"},countryiso3code:s.countryCode,date:p.date.slice(0,4),value:p.value})));
  let fetches=0;
  const fetcher=async url=>{fetches++;return {status:200,url,redirected:false,headers:new Headers({"content-type":"application/json"}),body:new Response(JSON.stringify([{pages:1},rows])).body};};
  const receipt=await executePortStorageCanary({bucket:env.FIXTURE,db:env.INDEX,snapshot,approval,writeApproval,clock:()=>at,fetcher});
  return Response.json({receipt,fetches});
 }catch(e){return Response.json({error:e.message},{status:422});}
}};
