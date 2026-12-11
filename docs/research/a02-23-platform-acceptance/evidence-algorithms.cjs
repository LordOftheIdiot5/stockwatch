'use strict';
const fail=m=>{throw Error(m)};
const str=x=>typeof x==='string'&&x.trim().length>0;
const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
const flags={publicationAuthorized:false,executionAuthorized:false};
const same=(a,b,ks)=>ks.every(k=>a[k]===b[k]);
function evidence(x,cutoff,resolve){if(!str(x?.sourceId)||!str(x?.recordId)||!day(x.observedOn)||x.observedOn>cutoff||typeof resolve!=='function'||resolve(x)!==true)fail('unresolved evidence');return {sourceId:x.sourceId,recordId:x.recordId,observedOn:x.observedOn};}
function concentration(rows,{asOf,resolve}){
 if(!day(asOf)||!Array.isArray(rows)||!rows.length)fail('input');const first=rows[0],ks=['denominator','period','geography','categoryType','vintage','unit'];
 if(!ks.every(k=>str(first[k]))||first.unit!=='fraction'||first.mutuallyExclusive!==true||!day(first.vintage)||first.vintage>asOf)fail('denominator');
 const seen=new Set();let sum=0,lo=0,hi=0,minSum=0;const refs=[];
 for(const r of rows){if(!same(r,first,ks)||r.mutuallyExclusive!==true||!str(r.category)||seen.has(r.category)||!Number.isFinite(r.share)||r.share<0||r.share>1||!Number.isFinite(r.roundingHalfWidth)||r.roundingHalfWidth<0||r.roundingHalfWidth>1)fail('share scope');seen.add(r.category);const l=Math.max(0,r.share-r.roundingHalfWidth),u=Math.min(1,r.share+r.roundingHalfWidth);sum+=r.share;minSum+=l;lo+=l*l;hi+=u*u;refs.push(evidence(r.evidence,asOf,resolve));}
 if(sum>1+1e-12||minSum>1+1e-12)fail('share sum');
 const remainder=Math.max(0,1-sum),nominalLower=rows.reduce((a,r)=>a+r.share*r.share,0);
 return {kind:'partial_distribution_bounds',nominalLower,nominalUpper:Math.min(1,nominalLower+remainder*remainder),conservativeLower:lo,conservativeUpper:Math.min(1,hi+(1-minSum)**2),unknownRemainder:remainder,exactHHI:null,scope:Object.fromEntries(ks.map(k=>[k,first[k]])),refs,limitation:'Unknown remainder may be split among unspecified mutually exclusive categories. Bounds are conservative with rounding, not measured HHI.',...flags};
}
const stages=['planned','consented','funded','awarded','signed','construction','commissioned'];
function transitions(rows,{asOf,resolve}){
 if(!day(asOf)||!Array.isArray(rows))fail('input');const groups=new Map(),ids=new Set();
 for(const r of rows){if(!str(r.id)||ids.has(r.id)||!str(r.projectId)||!str(r.scopeId)||!stages.includes(r.stage)||!day(r.effectiveOn)||r.effectiveOn>asOf||r.actual!==true)fail('project event');ids.add(r.id);const ref=evidence(r.evidence,asOf,resolve);if(r.effectiveOn>ref.observedOn)fail('chronology');const key=JSON.stringify([r.projectId,r.scopeId]);if(!groups.has(key))groups.set(key,[]);groups.get(key).push({...r,ref});}
 const out=[];for(const events of groups.values()){events.sort((a,b)=>a.effectiveOn.localeCompare(b.effectiveOn)||a.id.localeCompare(b.id));for(let i=1;i<events.length;i++){const a=events[i-1],b=events[i];if(a.effectiveOn===b.effectiveOn&&a.stage!==b.stage)fail('conflicting same-day stage');if(a.stage!==b.stage)out.push({projectId:a.projectId,scopeId:a.scopeId,from:a.stage,to:b.stage,fromDate:a.effectiveOn,toDate:b.effectiveOn,kind:stages.indexOf(b.stage)<stages.indexOf(a.stage)?'revision_or_regression_review':'documented_stage_change',refs:[a.ref,b.ref],supplierRevenue:null,...flags});}}
 return out;
}
function procurement(rows,{asOf,resolve}){
 if(!day(asOf)||!Array.isArray(rows))fail('input');const seen=new Set(),groups=new Map();
 for(const r of rows){if(!str(r.id)||seen.has(r.id)||!str(r.eventId)||!str(r.projectId)||!str(r.buyerId)||!str(r.scopeId)||!['award_decision','signed','delivered','commissioned','cancelled'].includes(r.stage)||!day(r.effectiveOn)||r.effectiveOn>asOf)fail('procurement identity');seen.add(r.id);const ref=evidence(r.evidence,asOf,resolve);if(r.effectiveOn>ref.observedOn)fail('chronology');if(r.amount!==null&&(!Number.isFinite(r.amount)||r.amount<0||!(/^[A-Z]{3}$/).test(r.currency)||!['firm_contract','option_inclusive','estimate','funding_commitment','service_contract'].includes(r.amountBasis)))fail('amount scope');if(r.supplierId!==null&&!str(r.supplierId))fail('supplier');if(!groups.has(r.eventId))groups.set(r.eventId,[]);groups.get(r.eventId).push({...r,ref});}
 return [...groups].map(([eventId,versions])=>{const first=versions[0];if(!versions.every(r=>same(r,first,['projectId','buyerId','scopeId','supplierId'])))fail('event identity conflict');versions.sort((a,b)=>a.effectiveOn.localeCompare(b.effectiveOn)||a.id.localeCompare(b.id));const sameDate=new Map();for(const r of versions){const sig=JSON.stringify([r.stage,r.amount,r.currency,r.amountBasis]);if(sameDate.has(r.effectiveOn)&&sameDate.get(r.effectiveOn)!==sig)fail('conflicting event revision');sameDate.set(r.effectiveOn,sig);}return {eventId,projectId:first.projectId,buyerId:first.buyerId,supplierId:first.supplierId,scopeId:first.scopeId,versions:versions.map(r=>({id:r.id,stage:r.stage,effectiveOn:r.effectiveOn,amount:r.amount,currency:r.currency,amountBasis:r.amountBasis,ref:r.ref})),latestStage:versions.at(-1).stage,actualRevenue:null,...flags};});
}
module.exports={concentration,transitions,procurement};
