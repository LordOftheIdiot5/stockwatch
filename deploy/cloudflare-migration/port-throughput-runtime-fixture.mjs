// Isolated workerd fixture; never a deployed or publicly routed Worker.
import {acquirePortBytes as acquire,reviewPortBytes,PORT_URL} from "./port-throughput-acquire.mjs";
import {verifyPortReplay,verifyPortChangeGate} from "./port-throughput-replay.mjs";
const acquirePortBytes=(f,opts={})=>acquire(f,{checkedAt:"2026-12-08T00:00:00.000Z",...opts});
export default {async fetch(request){
  const path=new URL(request.url).pathname;
  const snapshot=await request.json();
  const rows=snapshot.series.flatMap(s=>s.history.map(p=>({indicator:{id:"IS.SHP.GOOD.TU"},countryiso3code:s.countryCode,date:p.date.slice(0,4),value:p.value})));
  const bytes=new TextEncoder().encode(JSON.stringify([{pages:1},rows]));
  let calls=0;
  const fake=async(url,opts)=>{
    calls++;
    const req=new Request(url,opts);
    if(req.url!==PORT_URL||req.method!=="GET"||req.redirect!=="manual"||req.headers.get("Accept")!=="application/json")throw Error("request-contract");
    if(path==="/timeout"){
      return new Promise((_,reject)=>opts.signal.addEventListener("abort",()=>reject(Error("aborted")),{once:true}));
    }
    const stream=new ReadableStream({start(c){c.enqueue(bytes.slice(0,8));c.enqueue(bytes.slice(8));c.close();}});
    const native=new Response(stream,{headers:{"content-type":"application/json"}});
    return {status:native.status,redirected:false,url:PORT_URL,headers:native.headers,body:native.body};
  };
  if(path==="/timeout"){
    let error;
    try{await acquirePortBytes(fake,{timeoutMs:20});}catch(e){error=e.message;}
    return Response.json({calls,error});
  }
  if(path==="/oversize"){
    let error;
    try{await acquirePortBytes(fake,{maxBytes:10});}catch(e){error=e.message;}
    return Response.json({calls,error});
  }
  if(path!=="/replay")return new Response("Not found",{status:404});
  const result=reviewPortBytes(snapshot,await acquirePortBytes(fake),2026);
  return Response.json({calls,observations:result.normalized.reduce((n,s)=>n+s.history.length,0),geographies:result.normalized.length,assessment:result.assessment,normalization:verifyPortReplay(snapshot),protection:verifyPortChangeGate(snapshot)});
}};
