import {createHash} from 'node:crypto';
export function canonical(x){if(x===null||typeof x==='boolean'||typeof x==='string'||Number.isSafeInteger(x))return JSON.stringify(x);if(Array.isArray(x))return '['+x.map(canonical).join(',')+']';if(x&&Object.getPrototypeOf(x)===Object.prototype)return '{'+Object.keys(x).sort().map(k=>JSON.stringify(k)+':'+canonical(x[k])).join(',')+'}';throw Error('unsupported canonical value');}
export const digest=x=>createHash('sha256').update(canonical(x)).digest('hex');
const need=(x,m)=>{if(!x)throw Error(m)};
const text=x=>typeof x==='string'&&x.trim()===x&&x.length>0&&x.length<=200;
const hex=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
const url=x=>{try{const u=new URL(x);return u.protocol==='https:'&&!u.username&&!u.password&&!u.hash&&(!u.port||u.port==='443')}catch{return false}};
export function isin(x){return typeof x==='string'&&/^[A-Z]{2}[A-Z0-9]{9}[0-9]$/.test(x)&&[...x.replace(/[A-Z]/g,c=>String(c.charCodeAt(0)-55))].reverse().reduce((s,c,i)=>{const n=Number(c)*(i%2?2:1);return s+(n>9?n-9:n)},0)%10===0;}
export function org(x){return typeof x==='string'&&/^\d{9}$/.test(x)&&(()=>{const n=(11-[3,2,7,6,5,4,3,2].reduce((s,w,i)=>s+w*Number(x[i]),0)%11)%11;return n!==10&&n===Number(x[8])})();}
export const KINDS=Object.freeze(['identity','price','historical_prices','news','financials','sector','description','operating','issuer_identity','corporate_actions','earnings_dividends','contracts_capacity','briefing']);
const staticKinds=new Set(['identity','issuer_identity','sector','description']);
const listingKinds=new Set(['identity','price','historical_prices']), securityKinds=new Set(['corporate_actions','earnings_dividends']);
const denied=()=>({admissionAuthorized:false,executionAuthorized:false,collectionAuthorized:false,retentionAuthorized:false,derivedResearchAuthorized:false,publicationAuthorized:false,commercialRedistributionAuthorized:false});
const allowedKeys=(x,keys)=>x&&Object.getPrototypeOf(x)===Object.prototype&&Object.keys(x).every(k=>keys.includes(k));
const venue=(mic,symbol)=>mic+':'+symbol.toUpperCase();
export function plan({baseline,baselinePin,candidates,window,policyRevision,adapterRevision}){
 need(hex(baselinePin)&&digest(baseline)===baselinePin,'baseline pin mismatch');
 need(Array.isArray(baseline)&&Array.isArray(candidates)&&candidates.length<=1000,'bounded batch');
 need(typeof window==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(window)&&Number.isFinite(Date.parse(window))&&new Date(window).toISOString().slice(0,10)===window&&text(policyRevision)&&text(adapterRevision),'task revision/window');
 const known=new Map(),venues=new Map(),securities=new Map(),entityIds=new Set(),ids=new Set(),tasks=new Map(),proposals=[];
 for(const b of baseline){need(text(b.id)&&!known.has(b.id),'baseline duplicate');known.set(b.id,b);if(b.mic&&b.symbol){const v=venue(b.mic,b.symbol);need(!venues.has(v),'baseline venue collision');venues.set(v,b.id)}if(b.isin){need(isin(b.isin),'baseline ISIN');const old=securities.get(b.isin);need(!old||old===b.entityId,'ambiguous baseline security');need(text(b.entityId),'baseline security owner');securities.set(b.isin,b.entityId)}if(b.entityId)entityIds.add(b.entityId);}
 for(const c of [...candidates].sort((a,b)=>(['existing','new','unlisted','share_class','alias'].indexOf(a.kind)-['existing','new','unlisted','share_class','alias'].indexOf(b.kind))||String(a.id).localeCompare(String(b.id),'en'))){
  need(allowedKeys(c,['id','name','kind','entityId','mic','symbol','isin','registrationNumber','country','source','evidencePin','sector'])&&text(c.id)&&text(c.name)&&text(c.entityId)&&text(c.sector)&&url(c.source)&&hex(c.evidencePin)&&!ids.has(c.id),'candidate shape/duplicate');ids.add(c.id);
  const old=known.get(c.id),listed=c.kind!=='unlisted';let security=null,listing=null;
  if(listed){need(['existing','new','alias','share_class'].includes(c.kind)&&isin(c.isin)&&typeof c.mic==='string'&&/^[A-Z0-9]{4}$/.test(c.mic)&&typeof c.symbol==='string'&&/^[A-Za-z0-9.\-]+$/.test(c.symbol)&&c.registrationNumber===null&&c.country===null,'listed identity');
   const key=venue(c.mic,c.symbol);const owner=securities.get(c.isin);
   if(c.kind==='existing'){need(old&&old.mic===c.mic&&(!old.isin||old.isin===c.isin)&&(!old.entityId||old.entityId===c.entityId)&&(!old.symbol||venue(old.mic,old.symbol)===key),'existing mismatch');need(!owner||owner===c.entityId,'security owner mismatch')}
   else{need(!old&&c.id==='grid:'+c.mic+':'+c.symbol,'new listing identity');need(!venues.has(key),'venue symbol collision');if(c.kind==='alias')need(owner===c.entityId,'alias requires existing exact security owner');else{need(!owner,'security duplicate requires alias');if(c.kind==='share_class')need(entityIds.has(c.entityId),'share class requires existing issuer');else need(!entityIds.has(c.entityId),'new issuer collision')}}
   need(!venues.has(key)||venues.get(key)===c.id,'venue symbol collision');venues.set(key,c.id);securities.set(c.isin,c.entityId);security=c.isin;listing=key;
  }else{need(c.country==='NO'&&org(c.registrationNumber)&&c.entityId==='org:NO:'+c.registrationNumber&&c.id===c.entityId&&c.mic===null&&c.symbol===null&&c.isin===null&&(!old?!entityIds.has(c.entityId):old.entityId===c.entityId&&old.registrationNumber===c.registrationNumber&&!old.mic),'unlisted identity/collision');need(c.source==='https://virksomhet.brreg.no/nb/oppslag/enheter/'+c.registrationNumber||c.source==='https://virksomhet.brreg.no/en/oppslag/enheter/'+c.registrationNumber,'registry source');}
  entityIds.add(c.entityId);
  const slots=KINDS.map(kind=>{const applicable=listed||!listingKinds.has(kind)&&!securityKinds.has(kind)||kind==='identity';const scope=kind==='identity'&&!listed?'entity':listingKinds.has(kind)?'listing':securityKinds.has(kind)?'security':'entity';const target=scope==='entity'?c.entityId:scope==='security'?security:listing;const taskWindow=staticKinds.has(kind)?'identity_revision':window;const key=applicable?digest([kind,scope,target,taskWindow,policyRevision,adapterRevision]):null;const slot={kind,scope,target,taskId:key,availability:applicable?'requires_review':'not_applicable',...denied()};if(key){if(!tasks.has(key))tasks.set(key,{kind,scope,target,taskId:key,window:taskWindow,policyRevision,adapterRevision,evidencePins:[],...denied()});const t=tasks.get(key);if(!t.evidencePins.includes(c.evidencePin))t.evidencePins.push(c.evidencePin);t.evidencePins.sort();}return slot;});
  proposals.push({id:c.id,entityId:c.entityId,kind:c.kind,security,listing,sector:c.sector,evidencePin:c.evidencePin,identityStatus:'unverified_review_reference',existingRecord:!!old,benchmarkMember:old?.benchmarkMember===true,slots,...denied()});
 }
 return {baselineCount:baseline.length,baselinePin,proposals,tasks:[...tasks.values()].sort((a,b)=>a.taskId.localeCompare(b.taskId)),productionAuthorized:false};
}
// Incremental work comparison only. A prior digest is not a durable execution receipt.
export function delta(previous,next){const a=new Map(previous.tasks.map(t=>[t.taskId,digest(t)]));return next.tasks.filter(t=>{const d=a.get(t.taskId);need(!d||d===digest(t),'conflicting task revision');return !d});}
