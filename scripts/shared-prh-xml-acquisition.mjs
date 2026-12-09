// Offline-testable guarded PRH byte acquisition; no automatic call, persistence or XML parsing.
async function acquirePrhXml(fetchImpl,{businessId,financialDate,signal,maxBytes=4*1024*1024}={}){
 // Read only; caller must provide a deadline-bound AbortSignal and shared source pacing.
 if(typeof fetchImpl!=="function"||!signal||typeof signal.aborted!=="boolean"||signal.aborted)throw Error("invalid_request_or_signal");
 if(typeof businessId!=="string"||!/^\d{7}-\d$/.test(businessId)||businessId==="0000000-0")throw Error("invalid_business_id");
 const rem=[7,9,10,5,8,4,2].reduce((s,w,i)=>s+w*Number(businessId[i]),0)%11;
 if(rem===1||Number(businessId[8])!==(11-rem)%11)throw Error("invalid_checksum");
 if(typeof financialDate!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(financialDate)||!Number.isFinite(Date.parse(financialDate+"T00:00:00Z"))||new Date(financialDate+"T00:00:00Z").toISOString().slice(0,10)!==financialDate)throw Error("invalid_date");
 if(!Number.isSafeInteger(maxBytes)||maxBytes<1||maxBytes>4*1024*1024)throw Error("invalid_limit");
 const url=`https://avoindata.prh.fi/opendata-xbrl-api/v3/financial?businessId=${businessId}&financialDate=${financialDate}`;
 const response=await fetchImpl(url,{method:"GET",redirect:"error",signal,headers:{Accept:"application/xml, text/xml, application/xbrl+xml"}});
 if(response.redirected||response.url!==url)throw Error("unexpected_response_url");
 if(response.status===403||response.status===429||response.status===503)return {status:"deferred",httpStatus:response.status,retryAfter:response.headers.get("retry-after"),sourceUrl:url};
 if(response.status===404)return {status:"not-found",httpStatus:404,sourceUrl:url};
 if(response.status!==200)throw Error("unexpected_http_status");
 const mediaType=(response.headers.get("content-type")||"").split(";")[0].trim().toLowerCase();
 if(!["application/xml","text/xml","application/xbrl+xml"].includes(mediaType))throw Error("unsupported_media_type");
 const length=response.headers.get("content-length");
 if(length!==null&&(!/^\d+$/.test(length)||Number(length)>maxBytes))throw Error("invalid_content_length");
 if(!response.body||typeof response.body.getReader!=="function")throw Error("missing_stream");
 const reader=response.body.getReader();const chunks=[];let size=0;
 try{
  while(true){
   if(signal.aborted)throw Error("aborted");
   const {done,value}=await reader.read();
   if(signal.aborted)throw Error("aborted");
   if(done)break;
   if(!(value instanceof Uint8Array)||value.length===0)throw Error("invalid_chunk");
   size+=value.byteLength;if(size>maxBytes)throw Error("response_too_large");
   chunks.push(value.slice());
  }
  if(!size)throw Error("empty_response");
 }catch(e){try{await reader.cancel()}catch{}throw e}finally{reader.releaseLock()}
 const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length}
 return {status:"raw-unvalidated",sourceUrl:url,businessId,financialDate,mediaType,byteLength:size,etag:response.headers.get("etag"),lastModified:response.headers.get("last-modified"),bytes};
}

export {acquirePrhXml};
