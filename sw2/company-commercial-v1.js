// Existing public issuer disclosures only; exact listing ID, not fuzzy identity.
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const validDate=v=>typeof v==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(v)&&Number.isFinite(Date.parse(v))&&new Date(v).toISOString().slice(0,10)===v;
const source=v=>typeof v==="string"&&/^https:\/\/[a-z0-9.-]+(?::443)?(?:[/?#][^\s\\]*)?$/i.test(v)?v:null;
const phrase=v=>String(v??"Not reported").replaceAll("_"," ");
const fmt=v=>v.toLocaleString("en-GB",{maximumFractionDigits:8});
export function amount(a){
 if(!a||!Number.isFinite(a.value)||a.value<0||!a.currency||!a.basis)return "Amount not disclosed";
 if(a.comparison==="range"&&Number.isFinite(a.upperValue)&&a.upperValue>=a.value)return a.currency+" "+fmt(a.value)+"–"+fmt(a.upperValue)+" · "+phrase(a.basis);
 const prefix=({exact_reported:"",greater_than:"More than ",approximate:"Approximately ",up_to:"Up to "})[a.comparison];
 return prefix===undefined?"Amount basis unavailable":prefix+a.currency+" "+fmt(a.value)+" · "+phrase(a.basis);
}
export function companyEvidence(doc,id){
 if(doc?.schemaVersion!==1||!Array.isArray(doc.entities)||!Array.isArray(doc.relationships)||typeof id!=="string")return [];
 const entities=new Map(doc.entities.map(e=>[e.id,e]));if(entities.size!==doc.entities.length)return [];
 const exact=doc.entities.filter(e=>e.listingId===id);if(exact.length!==1)return [];
 const me=exact[0].id,out=[],seen=new Set();
 for(const r of doc.relationships){
  if(!r?.id||seen.has(r.id))return [];seen.add(r.id);
  if(r.from!==me&&r.to!==me)continue;
  if(r.evidenceStatus!=="issuer_disclosed"||r.actualCashFlow!==false||!validDate(r.disclosedOn)||!validDate(r.reviewedOn)||!source(r.sourceUrl)||!r.subject||!r.sourceLocator||!entities.has(r.from)||!entities.has(r.to))continue;
  const other=entities.get(r.from===me?r.to:r.from);
  out.push({...r,counterparty:other.name,direction:r.from===me?"Outgoing recorded relationship":"Incoming recorded relationship"});
 }
 return out.sort((a,b)=>b.disclosedOn.localeCompare(a.disclosedOn)||a.id.localeCompare(b.id));
}
export function filterEvidence(rows,year="all",kind="all",q=""){
 return rows.filter(r=>(year==="all"||r.disclosedOn.slice(0,4)===year)&&(kind==="all"||r.type===kind)&&[r.counterparty,r.subject,r.type,r.status].some(v=>String(v??"").toLowerCase().includes(q.trim().toLowerCase())));
}
const option=(v,l)=>'<option value="'+esc(v)+'">'+esc(l)+'</option>';
export function evidenceRows(rows){
 return rows.map(r=>{
 const history=(Array.isArray(r.history)?r.history:[]).filter(x=>validDate(x.disclosedOn)&&source(x.sourceUrl)).sort((a,b)=>a.disclosedOn.localeCompare(b.disclosedOn));
 return '<article class="cp-commercial-row" data-relationship-id="'+esc(r.id)+'"><p class="nk-label">'+esc(phrase(r.type))+' · '+esc(phrase(r.status))+'</p><h3>'+esc(r.counterparty)+'</h3><p>'+esc(r.subject)+'</p><dl><dt>Recorded direction</dt><dd>'+esc(r.direction)+'</dd><dt>Reported amount</dt><dd>'+esc(amount(r.amount))+'</dd><dt>Disclosed</dt><dd>'+esc(r.disclosedOn)+'</dd><dt>Reviewed</dt><dd>'+esc(r.reviewedOn)+'</dd></dl>'+(r.conditions?'<p>'+esc(r.conditions)+'</p>':'')+'<details><summary>Original source and revisions</summary><p><a href="'+esc(source(r.sourceUrl))+'" target="_blank" rel="noopener noreferrer">Original issuer disclosure</a> · '+esc(r.sourceLocator)+'</p>'+history.map(x=>'<p>'+esc(x.disclosedOn)+' · '+esc(amount(x.amount))+' · <a href="'+esc(source(x.sourceUrl))+'" target="_blank" rel="noopener noreferrer">Historical source</a></p>').join('')+'</details></article>';
 }).join("");
}
export function evidenceSection(rows){
 const missing='<p>No exact company-linked approved relationship observation loaded. Backlog, delivered capacity and actual cash flow are not inferred.</p>';
 return '<section class="nk-card cp-commercial" id="cp-commercial" aria-labelledby="cp-commercial-title"><h2 id="cp-commercial-title">Customers, suppliers &amp; contracts</h2><p class="nk-source">Historical issuer disclosures, not cash movements, market share or revenue forecasts. Contract ceilings, investments, financing and completed orders are distinct. No totals across incompatible amounts.</p>'+(rows.length?'<div class="cp-evidence-filters"><label>Disclosure year<select id="cp-evidence-year">'+option("all","All years")+[...new Set(rows.map(r=>r.disclosedOn.slice(0,4)))].sort().reverse().map(y=>option(y,y)).join("")+'</select></label><label>Relationship type<select id="cp-evidence-kind">'+option("all","All types")+[...new Set(rows.map(r=>r.type))].sort().map(k=>option(k,phrase(k))).join("")+'</select></label><label>Search evidence<input type="search" id="cp-evidence-query" maxlength="160"></label></div><p id="cp-evidence-count" role="status">'+rows.length+' / '+rows.length+' disclosed records</p><div class="cp-commercial-grid" id="cp-evidence-rows">'+evidenceRows(rows)+'</div>':missing)+'<p class="nk-source">Source-specific backlog, production capacity and contract delivery need separate approved evidence. Missing is not zero.</p></section>';
}
export function bindEvidence(root,rows){
 if(!rows.length)return;
 const get=id=>root.querySelector("#"+id);
 function draw(){const found=filterEvidence(rows,get("cp-evidence-year").value,get("cp-evidence-kind").value,get("cp-evidence-query").value);get("cp-evidence-count").textContent=found.length+" / "+rows.length+" disclosed records";get("cp-evidence-rows").innerHTML=evidenceRows(found)||"<p>No matching disclosed records.</p>";}
 for(const id of ["cp-evidence-year","cp-evidence-kind"])get(id).addEventListener("change",draw);get("cp-evidence-query").addEventListener("input",draw);
}
