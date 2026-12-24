// Isolated candidate contract only; not wired into the public or private Worker.
export const PORT_DASHBOARD_PATH="/api/research/port-throughput";
const headers={"content-type":"application/json; charset=utf-8","x-content-type-options":"nosniff","cache-control":"no-store"};
const reply=(body,status=200,head=false,extra={})=>new Response(head?null:JSON.stringify(body),{status,headers:{...headers,...extra}});
export async function portDashboardResponse(request,{enabled=false,read}={}){
 const u=new URL(request.url);
 if(u.pathname!==PORT_DASHBOARD_PATH)return null;
 if(enabled!==true)return reply({error:"not_found"},404,request.method==="HEAD");
 if(!["GET","HEAD"].includes(request.method))return reply({error:"method_not_allowed"},405,false,{allow:"GET, HEAD"});
 const head=request.method==="HEAD";
 if(u.search||u.username||u.password)return reply({error:"invalid_request"},400,head);
 // This is a fixed, public, rights-reviewed projection, never a generic object/index endpoint.
 if(request.headers.has("Authorization")||request.headers.has("Cookie"))return reply({error:"anonymous_request_required"},400,head);
 try{
  const r=await read();
  if(!r||r.storageWrites!==0||!r.data||!["verified-archive","static-fallback"].includes(r.mode)||!Array.isArray(r.data.series)||!r.data.series.length||!Number.isFinite(Date.parse(r.data.source?.lastSuccessAt)))throw Error("invalid-reader-result");
  if((r.mode==="verified-archive"&&r.data.source.status!=="ok")||(r.mode==="static-fallback"&&r.data.source.status!=="fallback"))throw Error("invalid-source-state");
  // Cache only successful archive reads. No stale-if-error or artificial acquisition timestamp.
  const policy=r.mode==="verified-archive"?"public, max-age=300, s-maxage=900":"no-store";
  return reply(r.data,200,head,{"cache-control":policy,"x-nordl-data-mode":r.mode});
 }catch{return reply({error:"dataset_unavailable"},503,head);}
}
