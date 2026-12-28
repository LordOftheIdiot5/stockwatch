/* Evidence-linked company network. Never promote review candidates to edges. */
(function(global){'use strict';
const types={supplies:'Supply',supply_contract:'Supply contract',service_contract:'Service contract',equity_investment:'Equity investment',financing:'Financing',debt_repayment:'Debt repayment',arrangement:'Financing arrangement',acquisition:'Proposed acquisition',partnership:'Partnership',asset_transfer:'Asset transfer'};
const colors={supplies:'#249b83',supply_contract:'#249b83',service_contract:'#b88a40',equity_investment:'#4d87db',financing:'#4d87db',debt_repayment:'#4d87db',arrangement:'#8a7bb8',acquisition:'#8a7bb8',partnership:'#8a7bb8',asset_transfer:'#249b83'};
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const validDate=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
const https=x=>{if(typeof x!=='string'||!/^https:\/\//.test(x)||x.trim()!==x)return null;try{const u=new URL(x);return u.protocol==='https:'&&!u.username&&!u.password?u.href:null}catch{return null}};
const text=x=>typeof x==='string'&&x.trim().length>0;
const slug=x=>text(x)&&/^[a-z0-9][a-z0-9-]*$/.test(x);
const key=x=>text(x)&&x===x.trim()&&/^[a-zA-Z0-9][a-zA-Z0-9._:=^ -]*\/?$/.test(x);
const record=x=>!!x&&typeof x==='object'&&!Array.isArray(x);
const fields=(x,names)=>record(x)&&Object.keys(x).every(k=>names.includes(k));
const unique=(rows,k)=>{
 const seen=new Set(),duplicates=new Set();
 for(const x of rows){const id=x?.[k];if(seen.has(id))duplicates.add(id);seen.add(id)}
 return x=>!!x&&!duplicates.has(x[k]);
};
const entityKeys='id name aliases listingId profileId isin cik memberId entityType'.split(' ');
const edgeKeys=('id from to type subject disclosedOn sourceUrl sourceLocator evidenceStatus reviewedOn amount actualCashFlow status conditions eventOn ownershipPercent discoveryNewsId endOn history operatingQuantity deliveryWindow holderRole holderRoleLocator holderRoleSourceUrl ownershipBasis stakeBasis basis').split(' ');
function validAmount(a){
 return a===null||fields(a,['value','upperValue','currency','comparison','basis'])&&
   Number.isSafeInteger(a.value)&&a.value>0&&text(a.currency)&&/^[A-Z]{3}$/.test(a.currency)&&text(a.basis)&&
   (a.comparison==='range'?Number.isSafeInteger(a.upperValue)&&a.upperValue>a.value:
    ['exact_reported','greater_than','approximate','up_to'].includes(a.comparison)&&!('upperValue' in a));
}
const statuses={
 supplies:['reported_supplier'],acquisition:['signed_pending_close'],arrangement:['reported_role'],
 asset_transfer:['completed','reported_acquisition'],debt_repayment:['reported_repayment'],
 equity_investment:['announced_investment','completed_at_disclosure','historical_formation','historical_holding',
                    'reported_completed_issuance','reported_investment','reported_joint_ownership','reported_ownership'],
 financing:['reported_financing','reported_signed_facility','signed_syndicate'],
 partnership:['alliance_member','announced_collaboration','announced_extension','historical_formation',
              'reported_partner','signed_at_announcement'],
 service_contract:['award_announced','conditional_commitment','reported_contract','reported_order','signed_at_announcement'],
 supply_contract:['award_announced','historical_reported_order','project_supply_award','reported_contract',
                  'reported_cooperation','reported_order','signed_at_announcement']
};
function validDetails(e){
 if(!statuses[e.type].includes(e.status))return false;
 if(!validAmount(e.amount)||!text(e.status)||!text(e.subject)||!text(e.sourceLocator)||!https(e.sourceUrl)||
    ['conditions','deliveryWindow','discoveryNewsId','holderRole','holderRoleLocator'].some(k=>k in e&&!text(e[k]))||
    ['ownershipBasis','stakeBasis','basis'].some(k=>k in e&&e[k]!=='share_capital')||
    ('holderRoleSourceUrl' in e&&e.holderRoleSourceUrl!==e.sourceUrl))return false;
 if('history' in e&&(!Array.isArray(e.history)||e.history.some(h=>
   !fields(h,['amount','sourceUrl','disclosedOn'])||!validAmount(h.amount)||!https(h.sourceUrl)||
   !validDate(h.disclosedOn)||h.disclosedOn>e.reviewedOn)))return false;
 const q=e.operatingQuantity;
 if('operatingQuantity' in e&&(!fields(q,['unit','value'])||!text(q.unit)||!(Number.isFinite(q.value)&&q.value>0)))return false;
 if(('eventOn' in e&&(!validDate(e.eventOn)||e.eventOn>e.disclosedOn))||
    ('endOn' in e&&!validDate(e.endOn))||
    ('ownershipPercent' in e&&!(Number.isFinite(e.ownershipPercent)&&e.ownershipPercent>0&&e.ownershipPercent<=100)))return false;
 if(e.status==='historical_holding'){
  // A narrative announcement can remain evidence without becoming a percentage.
  if(e.type!=='equity_investment')return false;
  if('ownershipPercent' in e)return !!e.eventOn&&e.subject===e.ownershipPercent+'% of share capital on '+e.eventOn;
  return !e.subject.includes('%');
 }
 return !('holderRole' in e||'holderRoleLocator' in e);
}
function graph(data){
 const nodes=new Map(),edges=[];
 if(!fields(data,['schemaVersion','compiledOn','notice','entities','relationships'])||data.schemaVersion!==1||
    ('notice' in data&&!text(data.notice))||
    !validDate(data.compiledOn)||Date.parse(data.compiledOn)>Date.now()||
    !Array.isArray(data.entities)||!Array.isArray(data.relationships))return {nodes,edges};
 const uniqueNode=unique(data.entities,'id'),uniqueEdge=unique(data.relationships,'id');
 for(const n of data.entities){
  if(!uniqueNode(n)||!fields(n,entityKeys)||!slug(n.id)||!text(n.name)||
     ['listingId','profileId','memberId','isin','cik','entityType'].some(k=>n[k]!=null&&!key(n[k]))||
     ('aliases' in n&&(!Array.isArray(n.aliases)||!n.aliases.every(text))))continue;
  nodes.set(n.id,n);
 }
 for(const e of data.relationships){
  if(!uniqueEdge(e)||!fields(e,edgeKeys)||!slug(e.id)||!nodes.has(e.from)||!nodes.has(e.to)||e.from===e.to||
     !text(e.type)||!Object.hasOwn(types,e.type)||e.evidenceStatus!=='issuer_disclosed'||e.actualCashFlow!==false||
     !validDate(e.disclosedOn)||!validDate(e.reviewedOn)||e.disclosedOn>e.reviewedOn||e.reviewedOn>data.compiledOn||
     !validDetails(e))continue;
  edges.push(e);
 }
 // The company page may receive a prefiltered graph. Intersect with the
 // original receipt so filtering a duplicate out first cannot establish proof.
 const result={nodes,edges};
 Object.defineProperty(result,'verified',{value(raw=data){
  const fresh=graph(raw);
  const allowed=new Set(fresh.edges),retained=new Map();
  for(const [id,n] of fresh.nodes)if(nodes.get(id)===n)retained.set(id,n);
  const once=unique(edges,'id');
  return {nodes:retained,edges:edges.filter(e=>once(e)&&allowed.has(e)&&retained.has(e.from)&&retained.has(e.to))};
 }});
 return result;
}
function neighborhood(g,id,kind='all',hops=1){
 if(!g.nodes.has(id))return {nodes:[],edges:[]};
 const allowed=g.edges.filter(e=>kind==='all'||e.type===kind),seen=new Set([id]);
 for(let i=0;i<hops;i++){const prior=new Set(seen);for(const e of allowed){if(prior.has(e.from)||prior.has(e.to)){seen.add(e.from);seen.add(e.to)}}}
 const edges=allowed.filter(e=>seen.has(e.from)&&seen.has(e.to)&&(hops>1||e.from===id||e.to===id));
 return {nodes:[...seen].map(i=>g.nodes.get(i)),edges};
}
function amountLabel(a){
 if(!a)return 'Amount not disclosed';
 if(a.comparison==='range'){const scale=a.upperValue>=1e9?[1e9,'bn']:a.upperValue>=1e6?[1e6,'m']:[1,''];return a.currency+' '+(a.value/scale[0]).toLocaleString('en-US')+'–'+(a.upperValue/scale[0]).toLocaleString('en-US')+(scale[1]?' '+scale[1]:'')+' · '+a.basis.replaceAll('_',' ');}
 const scale=a.value>=1e9?[1e9,'bn']:a.value>=1e6?[1e6,'m']:[1,''];
 return (a.comparison==='greater_than'?'> ':a.comparison==='approximate'?'≈ ':a.comparison==='up_to'?'Up to ':'')+a.currency+' '+(a.value/scale[0]).toLocaleString('en-US',{maximumFractionDigits:3})+(scale[1]?' '+scale[1]:'')+' · '+a.basis.replaceAll('_',' ');
}
function photo(data,listing){
 const rows=(data?.assets||[]).filter(a=>a?.listing===listing&&a.status==='imported'&&/^[a-z0-9-]+$/.test(a.id)&&a.localAsset==='assets/company/'+a.id+'.webp'&&Number.isInteger(a.width)&&a.width>0&&Number.isInteger(a.height)&&a.height>0&&Number.isInteger(a.bytes)&&a.bytes<=256000&&https(a.sourcePage)&&https(a.licenseUrl)&&a.author&&a.license&&a.caption&&a.alt);
 if(rows.length!==1)return '';
 const a=rows[0];return '<figure class="sw-company-photo"><img src="'+esc(a.localAsset)+'" alt="'+esc(a.alt)+'" width="'+a.width+'" height="'+a.height+'" loading="lazy" decoding="async"><figcaption>'+esc(a.caption)+' · '+esc(a.capturedOn)+' · '+esc(a.author)+' · <a href="'+esc(a.sourcePage)+'" target="_blank" rel="noopener noreferrer">Original photograph</a> · <a href="'+esc(a.licenseUrl)+'" target="_blank" rel="noopener noreferrer">'+esc(a.license)+'</a> · Resized / WebP</figcaption></figure>';
}
function mapHTML(g,selected,edges){
 const center=g.nodes.get(selected);if(!center)return '';
 const incoming=edges.filter(e=>e.to===selected),outgoing=edges.filter(e=>e.from===selected);
 const group=(rows,side)=>rows.length?rows.map(e=>{const id=side==='in'?e.from:e.to,n=g.nodes.get(id);return '<button type="button" class="sw-network-node" data-network-entity="'+esc(id)+'" style="--edge-color:'+colors[e.type]+'"><strong>'+esc(n.name)+'</strong><small>'+esc(types[e.type])+' · '+esc(e.subject)+'</small><span>'+esc(amountLabel(e.amount))+'</span></button>'}).join(''):'<p class="sw-meta">No documented connections in this direction.</p>';
 return '<div class="sw-network-map"><div class="sw-network-side"><h3>Incoming →</h3>'+group(incoming,'in')+'</div><div class="sw-network-center"><small>SELECTED COMPANY</small><strong>'+esc(center.name)+'</strong><small>'+esc(center.listingId||'No mapped stock listing')+'</small></div><div class="sw-network-side"><h3>→ Outgoing</h3>'+group(outgoing,'out')+'</div></div>';
}
function edgeHTML(g,e){
 return '<article class="sw-peer sw-network-evidence"><small>'+esc(types[e.type])+' · disclosed '+esc(e.disclosedOn)+'</small><strong>'+esc(g.nodes.get(e.from).name)+' → '+esc(g.nodes.get(e.to).name)+'</strong><span>'+esc(e.subject)+'</span><b>'+esc(amountLabel(e.amount))+'</b>'+(e.conditions?'<small>'+esc(e.conditions)+'</small>':'')+(e.deliveryWindow?'<small>Expected delivery: '+esc(e.deliveryWindow)+'</small>':'')+'<a class="sw-textlink" href="'+esc(https(e.sourceUrl))+'" target="_blank" rel="noopener noreferrer">'+esc(e.sourceLocator)+' ↗</a></article>';
}
function mount(root,data,{selected=null,review=null,photos=null}={}){
 if(!root)return;const g=graph(data);if(!g.nodes.size){root.innerHTML='<p class="sw-meta">Documented commercial network unavailable.</p>';return;}
 let id=g.nodes.has(selected)?selected:g.nodes.has('nvidia')?'nvidia':[...g.nodes.keys()][0],kind='all',hops=1;
 root.innerHTML='<section class="sw-panel sw-network-panel"><div class="sw-panel-hd"><div><h2>Commercial &amp; capital relationships</h2><small>'+g.nodes.size+' entities · '+g.edges.length+' documented relationships</small></div></div><div class="sw-panel-pad"><p class="sw-meta">Supply arrows show goods or services; investment and financing arrows show announced capital relationships. Contract amounts are not realized cash, sales or guaranteed revenue. Unmapped and private entities are included without inventing prices.</p><div class="sw-controls"><label>Company <select data-network-select aria-label="Select company">'+[...g.nodes.values()].sort((a,b)=>a.name.localeCompare(b.name)).map(n=>'<option value="'+esc(n.id)+'">'+esc(n.name)+'</option>').join('')+'</select></label><label>Relationship <select data-network-kind aria-label="Relationship type"><option value="all">All types</option>'+Object.entries(types).map(([k,v])=>'<option value="'+k+'">'+esc(v)+'</option>').join('')+'</select></label><label>Depth <select data-network-hops aria-label="Network depth"><option value="1">Direct</option><option value="2">Two hops</option></select></label></div><div data-network-view></div><div data-network-records></div><p class="sw-meta">'+(Array.isArray(review?.candidates)?review.candidates.length+' unverified news review leads are stored separately. ':'')+'Never infer a commercial relationship from a headline alone.</p></div></section>';
 const select=root.querySelector('[data-network-select]'),filter=root.querySelector('[data-network-kind]'),depth=root.querySelector('[data-network-hops]');
 function render(){
  select.value=id;const n=neighborhood(g,id,kind,hops),center=g.nodes.get(id);
  const photoHTML=center.listingId?photo(photos,center.listingId):'';
  root.querySelector('[data-network-view]').innerHTML=photoHTML+mapHTML(g,id,n.edges)+(hops===2?'<p class="sw-meta">Two-hop evidence includes connections between adjacent companies below.</p>':'');
  root.querySelector('[data-network-records]').innerHTML='<div class="sw-section-row"><h3>Source-backed connections</h3><small>'+n.edges.length+' records</small></div><div class="sw-intel-mini">'+(n.edges.map(e=>edgeHTML(g,e)).join('')||'<p class="sw-meta">No documented relationships match this filter.</p>')+'</div>';
 }
 select.addEventListener('change',()=>{id=select.value;render()});filter.addEventListener('change',()=>{kind=filter.value;render()});depth.addEventListener('change',()=>{hops=Number(depth.value);render()});root.addEventListener('click',e=>{const b=e.target.closest('[data-network-entity]');if(b&&g.nodes.has(b.dataset.networkEntity)){id=b.dataset.networkEntity;render()}});render();
}
function entityForListing(data,listing){
 if(!key(listing))return null;
 const matches=[...graph(data).nodes.values()].filter(n=>text(n.listingId)&&(n.listingId===listing||'ref:'+n.listingId===listing));
 return matches.length===1?matches[0].id:null;
}
const api={graph,neighborhood,amountLabel,photo,mount,entityForListing};if(typeof module==='object'&&module.exports)module.exports=api;else global.StockwatchRelationships=api;
})(typeof window!=='undefined'?window:{});
