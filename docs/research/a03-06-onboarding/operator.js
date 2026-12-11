// Private loopback-only client. The browser receives ONLY a server-verified A02 scratch projection.
// No client secrets or actual approval action. No new production backend.
const $=id=>document.getElementById(id);
const node=(tag,t)=>{const n=document.createElement(tag);n.textContent=t??"Not reported";return n;};
const text=(id,v)=>{$(id).textContent=v;};
const local=location.protocol==="http:"&&["127.0.0.1","localhost","[::1]"].includes(location.hostname);
const label=k=>k.replaceAll("_"," ");
let data=null,selected=null;
function draw(r){selected=r;const b=data;const tasks=b.tasks.filter(t=>t.subjectId===r.id);if(tasks.length!==13)throw Error("Incomplete capability state");
 $("on-review").hidden=false;text("on-name",r.name);text("on-identity",[r.kind==="unlisted"?"Unlisted entity":"Listed security",r.id,r.entityId,r.securityId,r.mic,r.symbol,r.isin,r.sector].filter(Boolean).join(" · "));
 text("on-rights","Scratch identity reviewed; source collection, retention, publication and execution not authorized. No live provider data.");
 text("on-cycle","Existing queue review cycles: "+b.cycles.length+" · latest "+b.cycles.at(-1)?.asOf+" · scratch only");
 text("on-summary","Historical backfill: "+label(tasks.find(t=>t.capability==="historical_prices").status)+" · last success below is offline review, not a live source refresh.");
 $("on-tasks").replaceChildren(...tasks.map(t=>{const tr=node("tr");tr.textContent="";tr.dataset.capability=t.capability;for(const v of [label(t.capability),label(t.status),String(t.attempts),t.lastAttempt,t.lastSuccess,t.nextEligible,t.reason])tr.append(node("td",v));return tr;}));
}
async function start(){if(!local)throw Error("Private operator surface disabled");const r=await fetch("/__a0306_verified_scratch",{cache:"no-store",credentials:"same-origin"});if(!r.ok)throw Error("Verified scratch projection unavailable");const b=await r.json();if(b.scope!=="scratch_a03_projection"||b.benchmarkCount!==521||b.admissionAuthorized!==false||b.executionAuthorized!==false||b.publicationAuthorized!==false||!Array.isArray(b.tasks)||!Array.isArray(b.cycles)||b.tasks.length!==39)throw Error("Invalid scratch projection");data=b;text("on-status","Verified A02 scratch generation "+b.generation+" · 521 original listings · "+b.delta.listings.length+" added scratch listings · "+b.delta.unlisted.length+" unlisted scratch entity");}
$("on-form").addEventListener("submit",e=>{e.preventDefault();$("on-results").replaceChildren();$("on-review").hidden=true;$("on-tasks").replaceChildren();if(!data)return;const q=$("on-query").value.trim().toLowerCase();const matches=[...data.delta.listings,...data.delta.unlisted].filter(r=>[r.name,r.id,r.symbol,r.isin,r.entityId].some(v=>String(v??"").toLowerCase().includes(q)));for(const r of matches){const b=node("button",r.name+" · "+r.id);b.type="button";b.className="nk-button nk-button--ghost";b.addEventListener("click",()=>draw(r));$("on-results").append(b);}if(!matches.length)$("on-results").append(node("p","No verified scratch match. No admission inferred."));if(matches.length===1)draw(matches[0]);});
start().catch(e=>text("on-status",e.message));

let scoped=null;
const stageSel=$("on-stage");
function drawStage(){
 if(!scoped)return;
 const s=scoped.snapshots[Number(stageSel.value)];
 text("on-stage-status","Generation "+s.generation+" · "+s.counts.listed+" listed · "+s.counts.unlisted+" unlisted · "+s.counts.cycles+" offline cycles · "+(s.retained?.changedRows??0)+" changed coverage records");
 text("on-revisions",s.revisionCount+" retained metadata revisions · price-date and news-count metadata, not live provider results");
 text("on-group-status",s.work.groups.length+" canonical work groups · "+s.work.groups.reduce((n,g)=>n+g.memberTaskIds.length,0)+" applicable slots · 9 duplicate subscriber jobs removed · no provider execution");
 const subj=selected?.id??s.subjects[0].id;
 // Signed group membership is tied to subject and capability by the server-side verifier.
 const map=s.states[subj]||{};const subject=s.subjects.find(r=>r.id===subj);
 $("on-stage-rows").replaceChildren(...Object.entries(map).map(([cap,status])=>{
  const scope=subject?.kind==="unlisted"&&cap==="identity"?"issuer":(["identity","price","historical_prices","earnings_dividends"].includes(cap)?"listing":cap==="corporate_actions"?"security":"issuer");
  const key=scope==="listing"?subj:scope==="security"?subject?.securityId:subject?.entityId;
  const g=s.work.groups.find(g=>g.capability===cap&&g.subject===key&&g.scope===scope);
  const tr=node("tr","");tr.dataset.capability=cap;for(const v of [label(cap),label(status),g?.scope??"Not applicable",g?label(g.status):"Not applicable"])tr.append(node("td",v));return tr;
 }));
}
stageSel.addEventListener("change",drawStage);
$("on-results").addEventListener("click",drawStage);
$("on-form").addEventListener("submit",drawStage);
async function loadStages(){if(!local)return;const r=await fetch("/__a0308_verified_scoped",{cache:"no-store",credentials:"same-origin"});if(!r.ok)throw Error("Scoped fixture unavailable");const b=await r.json();if(b.scope!=="scratch_a03_lifecycle_snapshots"||b.executionAuthorized!==false||b.publicationAuthorized!==false||b.snapshots?.length!==3)throw Error("Invalid scoped fixture");scoped=b;$("on-stages").hidden=false;drawStage();}
loadStages().catch(e=>text("on-status","Scoped replay unavailable: "+e.message));
