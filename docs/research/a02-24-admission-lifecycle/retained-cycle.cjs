'use strict';
// Reconcile retained scanner output, not a collector or a second scheduler.
const CAPS=['identity','price','historical_prices','news','financials','sector','description','operating','issuer_identity','corporate_actions','earnings_dividends','contracts_capacity','briefing'];
const FIELDS={identity:['identityStatus','mic','isin','figi'],price:['priceStatus','priceDate'],historical_prices:['licensedHistory'],news:['newsRecords','newsAssociation'],financials:['fundamentalsAvailable'],sector:['sector','sectorStatus'],description:['descriptionAvailable','description'],operating:['operatingMetricsAvailable']};
const IDENTITY=['id','name','mic','isin','figi','symbol','venue','entityId','securityId','identityStatus'];
const fail=m=>{throw Error(m)};
const value=(r,k)=>r[k]??null;
const sig=(r,fields)=>JSON.stringify(fields.map(k=>value(r,k)));
const day=x=>typeof x==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
function reconcile(registry,inventory,grid,previous,asOf,queueBuild){
 if(!day(asOf)||typeof inventory.generated!=='string'||!day(inventory.generated.slice(0,10))||!Number.isFinite(Date.parse(inventory.generated))||inventory.generated.slice(0,10)>asOf)fail('retained cutoff');
 if(previous&&Date.parse(inventory.generated)<=Date.parse(previous.generated))fail('retained snapshot not newer');
 if(inventory.summary?.listings!==500||inventory.records?.length!==500||grid.baselineCount!==500||grid.records?.length!==21||registry.benchmarkIds?.length!==521)fail('retained benchmark counts');
 const base=new Map(registry.listings.map(r=>[r.id,r]));const expected=new Set(registry.benchmarkIds),seen=new Set();
 const rows=[...inventory.records,...grid.records];
 for(const r of rows){const old=base.get(r.id);if(!old||!expected.has(r.id)||seen.has(r.id)||sig(old,IDENTITY)!==sig(r,IDENTITY))fail('retained identity drift');seen.add(r.id);if(r.priceDate!=null&&(!day(r.priceDate)||r.priceDate>asOf))fail('retained price date');}
 if(seen.size!==expected.size)fail('retained benchmark incomplete');
 const q=queueBuild({generated:inventory.generated,summary:{listings:rows.length},records:rows});
 const by=new Map(q.records.map(r=>[r.id,r.tasks]));if(by.size!==521)fail('existing queue coverage');
 const prior=new Map((previous?.rows??[]).map(r=>[r.id,r]));if(previous&&prior.size!==521)fail('prior retained coverage');
 const changes=Object.fromEntries(CAPS.map(c=>[c,0])), totals=Object.fromEntries(CAPS.map(c=>[c,{}]));let changedRows=0;
 const output=rows.map(r=>{const tasks=by.get(r.id);if(!tasks||Object.keys(tasks).length!==8||Object.keys(FIELDS).some(k=>!Object.hasOwn(tasks,k)))fail('existing queue capability shape');const before=prior.get(r.id);if(previous&&!before)fail('prior retained identity');let changed=false;
 const capabilities=Object.fromEntries(CAPS.map(c=>{const fingerprint=Object.hasOwn(FIELDS,c)?sig(r,FIELDS[c]):null;const old=before?.capabilities[c];if(previous&&!old)fail('prior retained capability');const delta=previous&&fingerprint!==old.fingerprint;if(delta){changes[c]++;changed=true;}
 const state=c==='historical_prices'&&r.licensedHistory!==true?'backfill_review_required':Object.hasOwn(FIELDS,c)?tasks[c]:'adapter_evidence_review_required';totals[c][state]=(totals[c][state]??0)+1;
 return [c,{fingerprint,state,phase:c==='historical_prices'&&r.licensedHistory!==true?'backfill_review':'refresh_review',executionAuthorized:false}];}));if(changed)changedRows++;return {id:r.id,capabilities};});
 return {generated:inventory.generated,asOf,benchmarkCount:521,capabilityCount:13,routeCount:521*13,changedRows,changes,totals,rows:output,executionAuthorized:false,publicationAuthorized:false};
}
module.exports={CAPS,reconcile};
