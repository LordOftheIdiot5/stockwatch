import {drawer,loadAll,companyUrl} from "../../../sw2/common-v2.js";
drawer();
const $=id=>document.getElementById(id),status=$("intake-status"),result=$("intake-result"),local=location.protocol==="http:"&&["127.0.0.1","localhost","[::1]"].includes(location.hostname);
const capabilities=["identity","price","historical prices","news","financials","sector","description","operating","issuer identity","corporate actions","earnings/dividends","contracts/capacity","briefing"];
const marketOnly=new Set(["price","historical prices","corporate actions","earnings/dividends"]);
const flags=Object.fromEntries(["admissionAuthorized","executionAuthorized","collectionAuthorized","retentionAuthorized","derivedResearchAuthorized","publicationAuthorized","commercialRedistributionAuthorized"].map(k=>[k,false]));
let request=null,records=[];
const text=(p,tag,t)=>{const n=document.createElement(tag);n.textContent=t;p.append(n);return n;};
function reset(){request=null;$("save-request").disabled=true;result.replaceChildren();$("intake-capabilities").textContent="Prepare a request first.";}
if(!local){status.textContent="Review intake is disabled outside a loopback server.";}
else{
 const d=await loadAll({listing:"data/listing-coverage-v1.json",grid:"data/grid-listing-expansion-v1.json"});
 if([d.listing?.records,d.grid?.records].every(Array.isArray)){records=[...d.listing.records,...d.grid.records];$("prepare").disabled=false;status.textContent="Registry available. Prepare a review request; no company will be admitted by this form.";}
 else status.textContent="Complete registry unavailable. Admission request disabled.";
}
function isinCheck(s){if(!/^[A-Z]{2}[A-Z0-9]{9}[0-9]$/.test(s))return false;const digits=[...s].map(c=>/[A-Z]/.test(c)?String(c.charCodeAt(0)-55):c).join("");let sum=0;[...digits].reverse().forEach((c,i)=>{const v=Number(c)*(i%2?2:1);sum+=Math.floor(v/10)+v%10;});return sum%10===0;}
$("intake").addEventListener("input",reset);
$("intake").addEventListener("submit",e=>{
 e.preventDefault();reset();if(!local||$("prepare").disabled)return;
 const input=Object.fromEntries([...new FormData(e.target)].map(([k,v])=>[k,String(v).trim()]));for(const k of ["mic","symbol","isin","country"])input[k]=input[k].toUpperCase();
 try{
  if(!input.name)throw Error("Legal company name is required.");
  const source=new URL(input.source);if(source.protocol!=="https:"||source.username||source.password)throw Error("Use a primary HTTPS evidence URL.");
  if(input.kind==="listed"&&(!/^[A-Z0-9]{4}$/.test(input.mic)||!/^[A-Z0-9][A-Z0-9. _-]{0,39}$/.test(input.symbol)||!isinCheck(input.isin)))throw Error("Listed candidates need MIC, exchange symbol and checksum-valid ISIN.");
  if(input.kind==="unlisted"&&(!/^[A-Z]{2}$/.test(input.country)||!input.registrationNumber||input.mic||input.symbol||input.isin))throw Error("Unlisted candidates need jurisdiction and registration number; remove listing fields.");
  const normalize=s=>String(s??"").trim().toUpperCase();
  const exact=records.filter(r=>input.isin&&normalize(r.isin)===input.isin||input.mic&&input.symbol&&normalize(r.mic)===input.mic&&normalize(r.symbol)===input.symbol);
  const names=records.filter(r=>normalize(r.name)===normalize(input.name));
  const matches=[...new Map([...exact,...names].map(r=>[r.id,r])).values()];
  request={schemaVersion:1,kind:"a03_company_admission_intake",status:"identity_review_required",candidate:{...input,source:source.href},possibleExistingListingIds:matches.map(r=>r.id),...flags};
  status.textContent="Review request prepared. No admission or execution authorized.";
  text(result,"h3",matches.length?"Possible existing registry matches — resolve before admission":"No exact selected-field match — not proof of absence");
  for(const r of matches){const p=text(result,"p","");const a=text(p,"a",r.name+" ("+r.id+")");a.href=companyUrl(r.id);}
  $("intake-capabilities").textContent=capabilities.map(k=>k+": "+(marketOnly.has(k)&&input.kind==="unlisted"?"not applicable":marketOnly.has(k)&&input.kind==="unknown"?"listing status unresolved":"await A02 capability and source approval")).join(" · ");
  $("save-request").disabled=false;
 }catch(err){status.textContent=err.message||"Invalid request.";}
});
$("save-request").addEventListener("click",()=>{if(!local||!request)return;const url=URL.createObjectURL(new Blob([JSON.stringify(request,null,2)+"\n"],{type:"application/json"}));const a=document.createElement("a");a.href=url;a.download="company-admission-review.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
