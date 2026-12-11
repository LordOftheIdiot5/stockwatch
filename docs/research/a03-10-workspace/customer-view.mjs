// Presentation-only template. No endpoints, credentials, role selection, tenant IDs,
// localStorage, persistence, provider work or admission. Mount only after A02 delivers
// a verified customer read model; contract mapping is intentionally not implemented.
export const capabilities=Object.freeze(["identity","price","historical_prices","news","financials","sector","description","operating","issuer_identity","corporate_actions","earnings_dividends","contracts_capacity","briefing"]);
const esc=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const text=(x,n=160)=>typeof x==="string"?x.trim().slice(0,n):"";
const statuses=new Set(["available","missing","review_required","not_applicable","unavailable"]);
const pref=(p={})=>({daily:p.daily===true,weekly:p.weekly===true,sections:[...new Set((Array.isArray(p.sections)?p.sections:[]).filter(x=>["markets","medicine","road_rail","aviation","energy","shipping","materials","housing","research"].includes(x)))].slice(0,9)});
export function displayModel(view=null){
 // Local presentation shape only, NOT a server authorization contract.
 // Unknown/private keys are discarded rather than spread into a DOM.
 if(!view||view.kind!=="customer_workspace_display")return {available:false,following:[],requests:[],preferences:pref(),actions:false};
 const seen=new Set();
 const following=(Array.isArray(view.following)?view.following:[]).slice(0,500).flatMap(r=>{
  const id=text(r.id),name=text(r.name);
  if(!id||!name||seen.has(id)||!["listed","unlisted"].includes(r.kind))return [];
  seen.add(id);
  const coverage=capabilities.map(k=>({key:k,state:statuses.has(r.coverage?.[k])?r.coverage[k]:"unavailable"}));
  return [{id,name,kind:r.kind,coverage}];
 });
 const requests=(Array.isArray(view.requests)?view.requests:[]).slice(0,100).flatMap(r=>{
  const label=text(r.label),state=text(r.state,60);
  return label&&["review_pending","duplicate_request","declined","resolved","withdrawn"].includes(state)?[{label,state}]:[];
 });
 return {available:true,following,requests,preferences:pref(view.preferences),actions:false};
}
export function renderCustomerWorkspace(view=null){
 const m=displayModel(view),title=m.available?"Verified customer display":"Account connection required";
 const company=m.following.map(r=>'<article class="nk-card cw-company"><h3>'+esc(r.name)+'</h3><p>'+esc(r.kind)+" · "+esc(r.id)+'</p><details><summary>Research availability</summary><dl>'+r.coverage.map(x=>'<div><dt>'+esc(x.key.replaceAll("_"," "))+'</dt><dd>'+esc(x.state.replaceAll("_"," "))+'</dd></div>').join("")+'</dl></details></article>').join("");
 const requests=m.requests.map(r=>'<li>'+esc(r.label)+' · '+esc(r.state.replaceAll("_"," "))+'</li>').join("");
 const sections=["markets","medicine","road_rail","aviation","energy","shipping","materials","housing","research"];
 const checkbox=(id,label,checked)=>'<label><input type="checkbox" disabled '+(checked?"checked ":"")+'id="'+esc(id)+'"> '+esc(label)+'</label>';
 return '<section class="nk-card cw-panel" aria-labelledby="cw-status-h"><h2 id="cw-status-h">'+title+'</h2><p class="nk-source">Read-only presentation template. An authenticated tenant projection and server permission contract are required. No saved account state, collector or billing action is enabled.</p></section>'+
 '<section class="nk-card cw-panel"><h2>Follow an existing company</h2><p>Following adds an existing canonical company to your research workspace. It does not create a company or run a collector.</p><label>Find a tracked company<input type="search" disabled></label><button type="button" class="nk-button" disabled>Follow</button><div class="cw-grid">'+(company||"<p>No verified followed companies supplied.</p>")+'</div></section>'+
 '<section class="nk-card cw-panel"><h2>Request additional research coverage</h2><p>A coverage request is a review request only. An operator must independently resolve identity, rights and admission. It cannot trigger collection or publication.</p><label>Company or dataset request<input disabled maxlength="160"></label><button type="button" class="nk-button nk-button--ghost" disabled>Request coverage review</button><h3>My requests</h3><ul>'+(requests||"<li>No verified requests supplied.</li>")+'</ul></section>'+
 '<section class="nk-card cw-panel"><h2>Research and briefing preferences</h2><p>Use the existing daily and completed-week N48 briefing system. Preference changes do not create delivery schedules.</p><fieldset disabled><legend>Briefing editions</legend>'+checkbox("cw-daily","Daily overview",m.preferences.daily)+checkbox("cw-weekly","Completed week",m.preferences.weekly)+'</fieldset><fieldset disabled><legend>Research sections</legend>'+sections.map(x=>checkbox("cw-"+x,x.replaceAll("_"," "),m.preferences.sections.includes(x))).join("")+'</fieldset><button type="button" class="nk-button" disabled>Save preferences</button></section>';
}
