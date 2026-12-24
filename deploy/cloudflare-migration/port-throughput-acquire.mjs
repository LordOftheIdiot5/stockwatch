// Standalone review-only collector adapter. Never imported by a deployed Worker.
// One GET, no redirect, no retry, no credentials, no storage/publication.
import {normalizePortRows,assessPortCandidate} from "./port-throughput-replay.mjs";
import {portYear,portUrl} from "./port-throughput-year.mjs";
export const PORT_URL=portUrl(2026); // pinned legacy parity fixture
export const MAX_BYTES=1500000;
export async function acquirePortBytes(fetcher,{timeoutMs=35000,maxBytes=MAX_BYTES,checkedAt=new Date().toISOString()}={}){
  const url=portUrl(portYear(checkedAt));
  if(typeof fetcher!=="function"||!Number.isInteger(timeoutMs)||timeoutMs<1||timeoutMs>35000||!Number.isInteger(maxBytes)||maxBytes<1||maxBytes>MAX_BYTES)throw Error("invalid-review-budget");
  const controller=new AbortController();
  let reader,timer,complete=false;
  const task=async()=>{
    const r=await fetcher(url,{method:"GET",redirect:"manual",headers:{Accept:"application/json"},signal:controller.signal});
    if(!r||r.status!==200||r.redirected||r.url!==url)throw Error("unexpected-response");
    if(!/^application\/json(?:\s*;|$)/i.test(r.headers.get("content-type")||""))throw Error("unexpected-content-type");
    const length=r.headers.get("content-length");
    if(length!==null&&(!/^\d+$/.test(length)||Number(length)>maxBytes))throw Error("response-limit");
    reader=r.body?.getReader();
    if(!reader)throw Error("missing-response-body");
    const chunks=[];let total=0;
    for(;;){
      const {done,value}=await reader.read();
      if(done)break;
      if(!(value instanceof Uint8Array))throw Error("invalid-body");
      total+=value.byteLength;
      if(total>maxBytes)throw Error("response-limit");
      chunks.push(value);
    }
    const bytes=new Uint8Array(total);let offset=0;
    for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.byteLength;}
    if(!total)throw Error("empty-body");
    complete=true;
    return bytes;
  };
  try{
    return await Promise.race([task(),new Promise((_,reject)=>{timer=setTimeout(()=>{reject(Error("review-timeout"));controller.abort();},timeoutMs);})]);
  }finally{
    clearTimeout(timer);
    if(!complete){controller.abort();if(reader)try{Promise.resolve(reader.cancel()).catch(()=>{});}catch{}}
    if(reader&&complete)reader.releaseLock();
  }
}
export function reviewPortBytes(snapshot,bytes,maxYear){
  portUrl(maxYear); // require explicit shared year, never silently default to 2026
  if(!(bytes instanceof Uint8Array)||!bytes.length||bytes.length>MAX_BYTES)throw Error("invalid-review-bytes");
  const payload=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));
  return {bytes:bytes.byteLength,assessment:assessPortCandidate(snapshot,payload,maxYear),normalized:normalizePortRows(payload,maxYear)};
}
