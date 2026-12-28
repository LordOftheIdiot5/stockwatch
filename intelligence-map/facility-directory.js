(()=>{'use strict';
const d=window.NORDL_FACILITY_DATA, host=document.getElementById('industryPanel')||document.querySelector('.v10-metrics')?.closest('section');
if(!host||!d||!Array.isArray(d.rows))return;
// The retained projection is a product-level source. A facility can occur
// more than once. Reject conflicting identities before assigning any site.
if(!d.rows.length || !/^[a-f0-9]{40}$/.test(d.sourceBlob) ||
   Object.keys(d).some(k=>!['scope','sourceBlob','rows'].includes(k)))return;
const fields='entry id name type country commodity status location operator date capacity unit code shared source1 source2'.split(' ');
const cleanLink=value=>{
 try{const u=new URL(value);return u.protocol==='https:' && !u.username && !u.password;}
 catch{return false;}
};
function isoDay(date){
 const parts=/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(date);
 if(!parts)return null;
 const day=parts[3]+'-'+parts[1].padStart(2,'0')+'-'+parts[2].padStart(2,'0');
 return Number.isFinite(Date.parse(day)) && new Date(day).toISOString().slice(0,10)===day &&
   Date.parse(day)<=Date.now()?day:null;
}
const conflict=new Set(), sites=new Map(), entries=new Set();
for(const row of d.rows){
 if(!row || typeof row.id!=='string')return;
 const key=JSON.stringify([row.name,row.operator,row.country,row.location,row.type,row.date,row.status]);
 if(Object.keys(row).length!==fields.length || !fields.every(k=>typeof row[k]==='string') ||
    !/^[A-Z]{3}\d{4}$/.test(row.id) || !row.entry.startsWith('FAC_'+row.id+'_') || entries.has(row.entry) ||
    !row.name.trim() || !row.operator.trim() || !isoDay(row.date) ||
    !cleanLink(row.source1) || (row.source2 && !cleanLink(row.source2)) ||
    !['Assumed active','Inactive'].includes(row.status) ||
    (sites.has(row.id) && sites.get(row.id)!==key))conflict.add(row.id);
 entries.add(row.entry);
 sites.set(row.id,key);
}
const rows=d.rows.filter(r=>!conflict.has(r.id));
if(!rows.length)return;
const E=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n}, unknown=s=>!s||s.trim()==='-999'||s.trim().toUpperCase()==='NA', show=s=>unknown(s)?'Not reported':s;
const section=E('section');section.className='panel v12-directory';section.id='facilityDirectory';host.after(section);
section.setAttribute('aria-label','Separate historical operator directory');
section.innerHTML='<div class="panelhead"><div><div class="label">USGS · retained facility evidence</div><h2>Historical operator directory</h2></div><a href="https://doi.org/10.5066/P1KEQASH" target="_blank" rel="noopener noreferrer">Source ↗</a></div><p id="facilityScope" class="muted"></p><div class="v12-filters"><label>Search<input id="facilitySearch" type="search" placeholder="Name, operator, locality or ID"></label><label>Country<select id="facilityCountry"></select></label><label>Commodity<select id="facilityCommodity"></select></label><label>Source status<select id="facilityStatus"></select></label></div><p id="facilityResult" role="status" aria-live="polite"></p><div id="facilityList" class="v12-list"></div><div class="v12-pages"><button type="button" id="facilityPrev">Previous</button><span id="facilityPage"></span><button type="button" id="facilityNext">Next</button></div><div id="facilityDetail" class="v12-detail" aria-live="polite"><p>Select a record to inspect source details.</p></div><p class="muted">No exact coordinates in H95. No map pins, inferred ownership, supplier links, current output or aggregate capacity. Source status is not independently verified. Shared capacity must not be added.</p>';
const $=id=>document.getElementById(id);$('facilityScope').textContent=d.scope+' · '+rows.length.toLocaleString()+' records / '+new Set(rows.map(r=>r.id)).size.toLocaleString()+' distinct facility IDs. Separate records, not issuer links. Global retained source: 1,768 records / 1,518 IDs. Not a current inventory.';
for(const [id,key] of [['facilityCountry','country'],['facilityCommodity','commodity'],['facilityStatus','status']]){const n=$(id);n.append(new Option('All',''));for(const v of [...new Set(rows.map(r=>r[key]))].sort())n.append(new Option(v,v));}
let page=0,filtered=[],selected=null;const size=10;
function detail(r){selected=r.entry;const box=$('facilityDetail'),dl=E('dl');box.replaceChildren(E('h3',r.name));const raw=unknown(r.capacity)||unknown(r.unit)?'Not reported':r.capacity+' '+r.unit+'/year (source-reported, not actual output; measurement basis not shown in this projection)';for(const [k,v] of [['Source entry',r.entry],['Facility ID',r.id],['Commodity',r.commodity],['Feature type',r.type],['Country / locality',r.country],['Location description',r.location],['Reported operator',r.operator],['Currentness date (as reported)',r.date],['Reported status',r.status],['Annual production capacity',raw],['Capacity code',r.code],['Shared capacity reference',r.shared],['Coordinates','Unavailable']])dl.append(E('dt',k),E('dd',show(v)));box.append(dl);if(r.code.includes('C')||r.shared.includes(','))box.append(E('p','Combined/shared capacity: do not sum across records.'));for(const value of [r.source1,r.source2]){if(unknown(value))continue;try{const u=new URL(value);if(!['https:','http:'].includes(u.protocol)||u.username||u.password)throw Error();const a=E('a','Source disclosure ↗');a.href=u.href;a.target='_blank';a.rel='noopener noreferrer';box.append(a,E('span',' '))}catch{box.append(E('p',value))}}for(const b of $('facilityList').querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.entry===selected));}
function render(){const n=$('facilityList');n.replaceChildren(...filtered.slice(page*size,(page+1)*size).map(r=>{const b=E('button');b.type='button';b.dataset.entry=r.entry;b.setAttribute('aria-pressed',String(r.entry===selected));b.append(E('strong',r.name),E('small',[r.country,r.commodity,r.status].join(' · ')),E('small',r.operator+' · '+r.id));b.onclick=()=>detail(r);return b}));$('facilityResult').textContent=filtered.length+' matching records · '+new Set(filtered.map(r=>r.id)).size+' distinct facility IDs';$('facilityPrev').disabled=page===0;$('facilityNext').disabled=(page+1)*size>=filtered.length;$('facilityPage').textContent=filtered.length?`${page*size+1}–${Math.min((page+1)*size,filtered.length)} of ${filtered.length}`:'No matching records';}
function filter(){const q=$('facilitySearch').value.trim().toLowerCase();filtered=rows.filter(r=>[['facilityCountry','country'],['facilityCommodity','commodity'],['facilityStatus','status']].every(([id,key])=>!$(id).value||$(id).value===r[key])&&(!q||[r.entry,r.id,r.name,r.location,r.operator,r.commodity].join(' ').toLowerCase().includes(q)));page=0;selected=null;$('facilityDetail').replaceChildren(E('p','Select a record to inspect source details.'));render();}
$('facilitySearch').oninput=filter;for(const id of ['facilityCountry','facilityCommodity','facilityStatus'])$(id).onchange=filter;$('facilityPrev').onclick=()=>{if(page>0){page--;render()}};$('facilityNext').onclick=()=>{if((page+1)*size<filtered.length){page++;render()}};filter();

// A name fragment is not an issuer ID. The source explicitly identifies
// this operator by its acronym. Do not match parents or strip legal suffixes.
const operatorLinks=new Map([
 ['unlisted:lkab',{kind:'unlisted',name:'LKAB',operator:'Luossavaara-Kiirunavaara AB (LKAB)'}]
]);
function showSites(){
 const box=$('issuerSites');
 if(!box)return;
 const key=box.dataset.company;
 const allowed=operatorLinks.get(key);
 const issuer=DATA.operators?.get(key);
 const exact=allowed && issuer?.name===allowed.name && issuer.kind===allowed.kind &&
   [...DATA.operators.values()].filter(x=>x.name===allowed.name||x.name===allowed.operator).length===1;
 const linked=exact?rows.filter(row=>row.operator===allowed.operator):[];
 if(!linked.length){
   box.replaceChildren(E('small',conflict.size?'Facility evidence incomplete.':'No verified Nordic operator match here.'));
   return;
 }
 const list=E('details'), unique=new Map(linked.map(row=>[row.id,row]));
 list.append(E('summary','Historical operating sites · '+unique.size),
   E('p','USGS · '+allowed.operator+'. Reported status only. Current operations and ownership are unverified.'),
   E('p','Exact coordinates unavailable. No facility pins.'));
 for(const row of unique.values()){
   const article=E('article'),status=E('span',row.status),date=isoDay(row.date);
   status.dataset.siteStatus=row.status==='Inactive'?'inactive':'assumed';
   article.dataset.siteId=row.id;
   const source=E('button','View source record · '+row.id);
   source.type='button';
   source.onclick=()=>{
     for(const id of ['facilityCountry','facilityStatus','facilityCommodity'])$(id).value='';
     $('facilitySearch').value=row.id;
     filter();
     detail(row);
     const target=$('facilityDetail');
     target.tabIndex=-1;
     target.focus({preventScroll:true});
     target.scrollIntoView({block:'center'});
   };
   article.append(E('b',row.name),status,E('small',[row.location,row.country,date].join(' · ')),source);
   list.append(article);
 }
 box.replaceChildren(list);
}
if(!document.body.classList.contains('embed')){
 window.NORDL_SHOW_SITES=showSites;
 showSites();
}
})();
