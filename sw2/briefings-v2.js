// Presentation adapter only. A02 owns authority, wire schema, storage and routes.
// No implicit endpoint or manifest fetch. The actual page mounts an empty index.
const LIMIT=2_000_000,kinds=['daily','weekly'],sources=new Set(['https://github.com/LordOftheIdiot5/stockwatch/blob/main/data/listing-coverage-v1.json','https://agtransport.usda.gov/Transportation-Costs/Grain-Transportation-Cost-Indicators/8uye-ieij','https://api.nve.no/doc/magasinstatistikk/']);
const need=(ok,msg)=>{if(!ok)throw Error(msg)};
const date=s=>typeof s==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const str=(v,n=200)=>typeof v==='string'&&v.length>0&&v.length<=n&&!/[\u0000-\u001f]/.test(v);
const sha=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
const mime={pdf:'application/pdf',json:'application/json',html:'text/html'};
function file(f,type){need(f&&sha(f.sha256)&&Number.isInteger(f.bytes)&&f.bytes>0&&f.bytes<=LIMIT&&f.mime===mime[type],'Invalid descriptor');return {sha256:f.sha256,bytes:f.bytes,mime:f.mime}}
function period(e){
 need(date(e.asOf)&&date(e.period?.start)&&date(e.period?.end),'Invalid dates');
 const a=Date.parse(e.period.start),b=Date.parse(e.period.end),d=Date.parse(e.asOf);
 need(e.kind==='daily'?a===b&&a===d:b-a===6*86400000&&new Date(a).getUTCDay()===1&&b===d-(new Date(d).getUTCDay()||7)*86400000,'Invalid edition period');
}
export function displayIndex(input){
 if(input==null)return {editions:[],latest:{}};
 need(input.scope==='approved_public_briefing_display'&&Array.isArray(input.editions)&&input.editions.length<=500&&input.latest&&typeof input.latest==='object','Invalid display index');
 const ids=new Set(),out=[];
 for(const e of input.editions){
  if(e.state!=='approved_public'||e.scope!=='public_aggregate'||e.supersededBy!=null)continue;
  need(str(e.id,120)&&/^[a-zA-Z0-9_-]+$/.test(e.id)&&!ids.has(e.id)&&kinds.includes(e.kind)&&Number.isInteger(e.revision)&&e.revision>=1&&sha(e.projectionSHA256),'Invalid edition');
  period(e);ids.add(e.id);
  const files={json:file(e.files?.json,'json'),html:file(e.files?.html,'html'),pdf:e.files?.pdf==null?null:file(e.files.pdf,'pdf')};
  need(files.json.sha256===e.projectionSHA256,'Projection mismatch');
  out.push({id:e.id,kind:e.kind,asOf:e.asOf,period:{start:e.period.start,end:e.period.end},revision:e.revision,files});
 }
 const latest={};for(const k of kinds){const id=input.latest[k];if(id!=null){need(out.some(e=>e.id===id&&e.kind===k),'Latest pointer unavailable or held');latest[k]=id}}
 return {editions:out.sort((a,b)=>b.period.end.localeCompare(a.period.end)||b.revision-a.revision||a.id.localeCompare(b.id)),latest};
}
export async function verifyArtifact(descriptor,result){
 need(result&&result.bytes instanceof Uint8Array&&result.mime===descriptor.mime&&result.bytes.length===descriptor.bytes&&result.bytes.length<=LIMIT,'Artifact MIME or length mismatch');
 const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',result.bytes)),x=>x.toString(16).padStart(2,'0')).join('');
 need(hash===descriptor.sha256,'Artifact hash mismatch');
 if(descriptor.mime==='application/pdf')need(new TextDecoder().decode(result.bytes.slice(0,5))==='%PDF-','Invalid PDF signature');
 return result.bytes;
}
function checkedProjection(raw,e){
 const p=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(raw));
 need(p.schemaVersion===1&&p.publication==='approved_public'&&p.kind===e.kind&&p.asOf===e.asOf&&p.period?.start===e.period.start&&p.period?.end===e.period.end&&str(p.notice,800)&&str(p.renderer,80)&&Array.isArray(p.sections)&&p.sections.length<=20,'Invalid approved projection');
 const sections=p.sections.map(s=>{
  need(str(s.title)&&str(s.note,1000)&&Array.isArray(s.rows)&&s.rows.length<=30&&(s.source===null||sources.has(s.source)),'Invalid section');
  return {title:s.title,note:s.note,source:s.source,rows:s.rows.map(r=>{need(Array.isArray(r)&&r.length===2&&str(r[0],240)&&str(r[1],400),'Invalid row');return [r[0],r[1]]})};
 });
 return {notice:p.notice,renderer:p.renderer,sections};
}
function node(tag,txt,cls){const n=document.createElement(tag);if(txt!=null)n.textContent=txt;if(cls)n.className=cls;return n}
function action(label,disabled=false){const b=node('button',label,'nk-button nk-button--ghost br-action');b.type='button';b.disabled=disabled;return b}
const size=n=>(n/1000).toFixed(1)+' kB';
export function mountBriefings(root,{index=null,readArtifact=null}={}){
 let model;try{model=displayIndex(index)}catch{model={editions:[],latest:{}}}
 let token=0,blobURL=null;
 const panel=()=>node('section',null,'nk-card br-panel');
 function reset(){token++;if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null}root.replaceChildren()}
 function meta(e){const dl=node('dl',null,'br-meta');for(const [k,v] of [['Report date',e.asOf],['Reporting period',e.period.start+' to '+e.period.end],['Scope','Approved public aggregates'],['Revision',String(e.revision)],['PDF',e.files.pdf?size(e.files.pdf.bytes):'Unavailable']]){const d=node('div');d.append(node('dt',k),node('dd',v));dl.append(d)}return dl}
 async function select(e){
  reset();const run=token,p=panel(),status=node('p','Verifying approved edition…','nk-source');status.setAttribute('role','status');
  const pdf=action('Download PDF — unavailable',true),body=node('div');p.append(node('h2',e.kind==='daily'?'Daily Brief':'Weekly Brief'),meta(e),status,pdf,body);root.append(p);
  try{
   need(typeof readArtifact==='function','No approved publication adapter');
   const raw=await verifyArtifact(e.files.json,await readArtifact(e.id,'json',e.files.json));
   await verifyArtifact(e.files.html,await readArtifact(e.id,'html',e.files.html));
   const data=checkedProjection(raw,e);if(token!==run)return;
   body.append(node('p',data.notice,'nk-source'));
   for(const s of data.sections){const sec=node('section');sec.append(node('h3',s.title),node('p',s.note));const dl=node('dl',null,'br-facts');for(const [k,v] of s.rows){const d=node('div');d.append(node('dt',k),node('dd',v));dl.append(d)}if(s.rows.length)sec.append(dl);if(s.source){const a=node('a','Original source','br-source');a.href=s.source;a.rel='noopener noreferrer';sec.append(a)}body.append(sec)}
   status.textContent='Verified reading view · '+data.renderer;
   if(e.files.pdf){
    try{
     const rawPDF=await verifyArtifact(e.files.pdf,await readArtifact(e.id,'pdf',e.files.pdf));
     if(token!==run)return;
     blobURL=URL.createObjectURL(new Blob([rawPDF],{type:'application/pdf'}));pdf.textContent='Download PDF · '+size(rawPDF.length);pdf.disabled=false;
     pdf.onclick=()=>{if(token!==run||!blobURL)return;const a=node('a');a.href=blobURL;a.download='nordl-'+e.kind+'-'+e.period.end+'-r'+e.revision+'.pdf';a.click()};
    }catch{if(token===run)status.textContent='Verified reading view · PDF unavailable or failed integrity verification.'}
   }
  }catch{if(token===run){body.replaceChildren();status.textContent='Approved edition unavailable or failed integrity verification.'}}
 }
 function draw(){
  reset();const view=['#daily','#weekly','#archive'].includes(location.hash)?location.hash.slice(1):'daily';
  document.querySelectorAll('[data-view]').forEach(a=>{if(a.dataset.view===view)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')});
  document.querySelectorAll('.sw2-nav a,.sw2-drawer a').forEach(a=>{if((a.getAttribute('href')||'').startsWith('briefings-v2.html#')){const on=a.getAttribute('href')==='briefings-v2.html#'+view;a.classList.toggle('active',on);if(on)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')}});
  const p=panel();p.append(node('h2',view==='archive'?'Briefing Archive':view==='daily'?'Daily Brief':'Weekly Brief'));root.append(p);
  if(view!=='archive'){
   const e=model.editions.find(x=>x.id===model.latest[view]);if(e){select(e);return}
   const s=node('p','No approved edition available. Review previews are not published.','nk-source');s.setAttribute('role','status');p.append(s,action('Download PDF — unavailable',true));return
  }
  const f=node('div',null,'br-filters'),type=node('select'),day=node('input');day.type='date';type.append(new Option('All editions','all'),new Option('Daily','daily'),new Option('Weekly','weekly'));for(const [label,c] of [['Edition type',type],['Period ending',day]]){const l=node('label',label);l.append(c);f.append(l)}
  const list=node('ul',null,'br-editions'),status=node('p');status.setAttribute('role','status');p.append(f,status,list);
  const filter=()=>{list.replaceChildren();const rows=model.editions.filter(e=>(type.value==='all'||e.kind===type.value)&&(!day.value||e.period.end===day.value));status.textContent=rows.length?rows.length+' approved editions':'No approved editions match these filters.';
   for(const e of rows){const li=node('li'),b=action('Read edition');li.append(node('span',(e.kind==='daily'?'Daily':'Weekly')+' · '+e.period.end+' · r'+e.revision+' · '+(e.files.pdf?size(e.files.pdf.bytes):'PDF unavailable')),b);b.onclick=()=>select(e);list.append(li)}};
  type.onchange=filter;day.onchange=filter;filter();
 }
 addEventListener('hashchange',draw);draw();
 return ()=>{removeEventListener('hashchange',draw);reset()};
}
const root=document.getElementById('br-reader');
if(root)mountBriefings(root);
const btn=document.querySelector('.sw2-menu'),drawer=document.getElementById('sw2-drawer'),nav=document.querySelector('.sw2-nav');
if(btn&&drawer&&nav){drawer.innerHTML=nav.innerHTML;btn.onclick=()=>{drawer.hidden=!drawer.hidden;btn.setAttribute('aria-expanded',String(!drawer.hidden))}}
