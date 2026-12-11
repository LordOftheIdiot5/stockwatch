const $=id=>document.getElementById(id);
const make=(tag,t)=>{const n=document.createElement(tag);if(t!==undefined)n.textContent=String(t);return n;};
const money=v=>new Intl.NumberFormat("en-GB",{style:"currency",currency:"GBP"}).format(v);
const month=v=>v??"Not specified";
const key=r=>JSON.stringify([r.market,r.product,r.ingredient,r.strength,r.pack,r.currency,r.priceType,r.sourceId]);
const pairRows=rows=>{const g=new Map();for(const r of rows){if(r.sourceId!=="nhs-mounjaro")continue;const k=key(r);if(!g.has(k))g.set(k,[]);g.get(k).push(r);}return [...g.values()].flatMap(rs=>{const before=rs.filter(r=>r.effectiveFrom===null&&r.effectiveTo==="2025-08"),after=rs.filter(r=>r.effectiveFrom==="2025-09");return rs.length===2&&before.length===1&&after.length===1&&before[0].amount>0?[{before:before[0],after:after[0]}]:[];});};
function validate(d){
 if(d?.kind!=="medicine_public_projection"||d.schemaVersion!==1||d.candidateBlob!=="6ce1a79c4b7e5c967e86f63bdb99e9a42eac4cec"||d.approvalBlob!=="1b0a23d95dd4c2650ea147248b005640339a3ba6"||d.historicalPriceReferences?.length!==19||d.regulatoryEvents?.length!==2||!Array.isArray(d.currentPrices)||d.currentPrices.length!==0||d.sources?.length!==4)throw Error();
 const sources=new Map(d.sources.map(s=>[s.id,s]));if(sources.size!==4||d.sources.some(s=>!s.attribution||!s.licenceUrl||!s.url))throw Error();
 if(new Set([...d.historicalPriceReferences,...d.regulatoryEvents].map(r=>r.id)).size!==21||d.historicalPriceReferences.some(r=>r.currentPriceEligible!==false||r.currency!=="GBP"||!Number.isFinite(r.amount)||r.amount<=0||!["nhs-mounjaro","nhs-dec"].includes(r.sourceId)||!sources.has(r.sourceId))||d.regulatoryEvents.some(r=>!["fda-25","fda-26"].includes(r.sourceId)||!sources.has(r.sourceId)||!Number.isSafeInteger(r.participants)||r.participants<=0))throw Error();
 if(pairRows(d.historicalPriceReferences).length!==6)throw Error();return sources;
}
function link(p,url,label){const u=new URL(url);if(u.protocol!=="https:"||u.username||u.password)throw Error();const a=make("a",label);a.href=u.href;a.target="_blank";a.rel="noopener noreferrer";p.append(a);}
function cite(p,s){p.append(make("p",s.attribution+" · "+s.locator+" · "+s.limitations));link(p,s.url,"Official source");p.append(document.createTextNode(" · "));link(p,s.licenceUrl,s.licence);}
async function main(){
 try{
  const res=await fetch("data/medicine-public-v1.json",{cache:"no-cache"});if(!res.ok)throw Error();const d=await res.json(),sources=validate(d);
  const products=[...new Set(d.historicalPriceReferences.map(r=>r.product))].sort();
  for(const p of products){const o=make("option",p);o.value=p;$("med-product").append(o);}
  function draw(){
   const selected=$("med-product").value,rows=d.historicalPriceReferences.filter(r=>selected==="all"||r.product===selected),body=$("med-price-rows"),chart=$("med-comparison"),refs=$("med-sources");body.replaceChildren();chart.replaceChildren();refs.replaceChildren();
   $("med-selection").textContent=rows.length+" of 19 dated NHS reimbursement references · not retail prices";
   for(const r of rows){const tr=make("tr");for(const v of [r.product,r.strength,r.pack,money(r.amount),month(r.effectiveFrom),month(r.effectiveTo),r.priceType,r.dateBasis])tr.append(make("td",v));const td=make("td");link(td,sources.get(r.sourceId).url,"NHSBSA");tr.append(td);body.append(tr);}
   const pairs=pairRows(rows);if(!pairs.length)chart.append(make("p","No approved same-package tariff change pair for this selection."));
   else{const max=Math.max(...pairs.flatMap(p=>[p.before.amount,p.after.amount]));for(const {before,after} of pairs){const card=make("div");card.className="sp-compare";card.append(make("h3",before.strength+" · "+before.pack));for(const [r,label,cls] of [[before,"Previous tariff (through August 2025)","before"],[after,"Redetermined tariff (from September 2025)","after"]]){const row=make("div");row.className="sp-med-bar";row.append(make("span",label+" · "+money(r.amount)));const track=make("div");track.className="sp-med-track";const bar=make("div");bar.className="sp-med-fill "+cls;bar.style.width=(100*r.amount/max)+"%";track.append(bar);row.append(track);card.append(row);}card.append(make("p","Reported tariff change: +"+((after.amount/before.amount-1)*100).toFixed(1)+"%"));chart.append(card);}}
   for(const id of new Set(rows.map(r=>r.sourceId)))cite(refs,sources.get(id));
  }
  $("med-product").addEventListener("change",draw);draw();
  const list=$("med-events");for(const r of d.regulatoryEvents){const article=make("article");article.className="sp-compare";article.append(make("h3",r.eventDate+" · "+r.product+" · "+r.kind),make("p",r.company+" · "+r.jurisdiction),make("p",r.summary),make("p","Supporting study: "+r.trialName+" · "+r.trialId+" · "+r.participants.toLocaleString("en-GB")+" participants"));cite(article,sources.get(r.sourceId));list.append(article);}
  $("med-total").textContent="21";$("med-status").textContent="19 dated tariff references · 2 FDA regulatory events · snapshot "+d.asOf;$("med-price-content").hidden=false;$("med-events").hidden=false;$("med-event-status").textContent="Two source-dated regulatory events; not treatment advice or an efficacy comparison.";
 }catch{$("med-total").textContent="Unavailable";$("med-status").textContent="Approved medicine research unavailable.";$("med-price-content").hidden=true;$("med-events").hidden=true;$("med-event-status").textContent="Regulatory evidence unavailable.";}
}
main();
