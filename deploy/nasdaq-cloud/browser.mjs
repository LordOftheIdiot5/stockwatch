// Browser Run uses normal visible official CSV controls; no challenge solving,
// hidden endpoint replay, alternate identity, or local browser.
export const script = String(async ({page})=>{
 const portal="https://tradereports.nasdaq.com/shares/trade-reports/post-trade";
 const name=/^NordicEquity-posttrade-\d{4}-\d{2}-\d{2}T\d{4}(?:\.csv)?$/;
 const res=await page.goto(portal,{waitUntil:"domcontentloaded",timeout:10000});
 if(!res||res.status()!==200||page.url()!==portal)return {status:"portal_unavailable"};
 const loc=page.getByText(name);
 try{await loc.first().waitFor({state:"visible",timeout:5000});}catch{return {status:"reports_not_visible"};}
 const names=[...new Set((await loc.allTextContents()).map(s=>s.trim()).filter(s=>name.test(s)))].sort();
 // Exclude the newest potentially partially delayed minute.
 if(names.length<6)return {status:"insufficient_reports"};
 const files=[];let total=0;
 for(const n of names.slice(-6,-1)){
  if(page.url()!==portal)return {status:"unexpected_navigation"};
  const a=page.getByText(n,{exact:true});if(await a.count()!==1||!await a.isVisible())return {status:"ambiguous_report"};
  const pending=page.waitForEvent("download",{timeout:5000});await a.click({timeout:3000});const dl=await pending;
  if(dl.suggestedFilename()!==n.replace(/\.csv$/,"")+".csv"||!/^https:\/\/tradereports\.nasdaq\.com\/|^blob:https:\/\/tradereports\.nasdaq\.com\//.test(dl.url()))return {status:"unexpected_download"};
  // Supported Playwright download stream is required. If not available in
  // Browser Run, fail closed; do not guess an alternative endpoint.
  if(typeof dl.createReadStream!=="function")return {status:"download_stream_unsupported"};
  const stream=await dl.createReadStream();if(!stream)return {status:"download_stream_unavailable"};
  const decoder=new TextDecoder("utf-8",{fatal:true});let text="";
  for await(const part of stream){total+=part.byteLength;if(total>4*1024*1024)return {status:"download_limit"};text+=decoder.decode(part,{stream:true});}
  text+=decoder.decode();files.push({name:dl.suggestedFilename(),text});await dl.delete();
 }
 return {status:"ok",files};
});
