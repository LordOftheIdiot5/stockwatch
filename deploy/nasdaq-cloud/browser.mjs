// Normal official report downloads only. No challenge bypass or hidden endpoint.
export async function runBrowser({page}){
 const portal="https://tradereports.nasdaq.com/shares/trade-reports/post-trade";
 const name=/^NordicEquity-posttrade-\d{4}-\d{2}-\d{2}T\d{4}(?:\.csv)?$/;
 let stage="navigation",completed=0;
 // v4: record only a fixed category for the portal document request, so a
 // navigation timeout says whether the browser's request was sent, answered
 // or failed at DNS/connection/TLS. No URL, header or message leaves here.
 let network="request_not_seen";
 const isPortal=r=>{try{return r.url()===portal&&r.isNavigationRequest();}catch{return false;}};
 const failure=t=>/NAME_NOT_RESOLVED/.test(t)?"failed_dns":/TIMED_OUT/.test(t)?"failed_timeout":/SSL|CERT/.test(t)?"failed_tls":/BLOCKED/.test(t)?"failed_blocked":/ABORTED/.test(t)?"failed_aborted":/CONNECTION|EMPTY_RESPONSE|UNREACHABLE|DISCONNECTED/.test(t)?"failed_connection":"failed_other";
 if(typeof page.on==="function"){
  page.on("request",r=>{if(isPortal(r)&&network==="request_not_seen")network="request_pending";});
  page.on("response",r=>{try{if(isPortal(r.request()))network="response_received";}catch{}});
  page.on("requestfailed",r=>{if(isPortal(r)&&network!=="response_received")network=failure(String(r.failure()?.errorText||""));});
 }
 try{
  // Wait for the document response, then for the advertised report list;
  // do not require all page resources to finish before looking for the controls.
  const res=await page.goto(portal,{waitUntil:"commit",timeout:35000});
  if(!res||res.status()!==200||page.url()!==portal)return {status:"portal_unavailable",stage,completed,httpStatus:res?.status()||0};
  stage="report_list";
  const loc=page.getByText(name);
  await loc.first().waitFor({state:"visible",timeout:12000});
  const names=[...new Set((await loc.allTextContents()).map(s=>s.trim()).filter(s=>name.test(s)))].sort();
  if(names.length<6)return {status:"insufficient_reports",stage,completed};
  const files=[];let total=0;
  for(const n of names.slice(-6,-1)){
   stage="report_control";
   if(page.url()!==portal)return {status:"unexpected_navigation",stage,completed};
   const a=page.getByText(n,{exact:true});
   if(await a.count()!==1||!await a.isVisible())return {status:"ambiguous_report",stage,completed};
   stage="download_event";
   const [dl]=await Promise.all([page.waitForEvent("download",{timeout:6000}),a.click({timeout:4000})]);
   if(dl.suggestedFilename()!==n.replace(/\.csv$/,"")+".csv"||!/^https:\/\/tradereports\.nasdaq\.com\/|^blob:https:\/\/tradereports\.nasdaq\.com\//.test(dl.url()))return {status:"unexpected_download",stage,completed};
   stage="download_stream";
   if(typeof dl.createReadStream!=="function")return {status:"download_stream_unsupported",stage,completed};
   const stream=await dl.createReadStream();
   if(!stream)return {status:"download_stream_unavailable",stage,completed};
   const decoder=new TextDecoder("utf-8",{fatal:true});let text="";
   for await(const part of stream){total+=part.byteLength;if(total>4*1024*1024)return {status:"download_limit",stage,completed};text+=decoder.decode(part,{stream:true});}
   text+=decoder.decode();
   files.push({name:dl.suggestedFilename(),text});completed++;
   // Session is closed by the collector; no filesystem or download delete
   // operation is needed in this isolated browser.
  }
  return {status:"ok",files};
 }catch(e){
  const message=String(e?.message||"");
  const kind=e?.name==="TimeoutError"||/timeout|timed out/i.test(message)?"timeout":e?.name==="TypeError"?"type_error":/not supported|not implemented|unsupported/i.test(message)?"unsupported":"exception";
  return stage==="navigation"?{status:stage+"_"+kind,stage,completed,network}:{status:stage+"_"+kind,stage,completed};
 }
}
export const script=String(runBrowser);
