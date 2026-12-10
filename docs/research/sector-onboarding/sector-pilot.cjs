'use strict';
const {build}=require('../../../scripts/listing_enrichment_queue.cjs');
const extended=['issuer_identity','corporate_actions','earnings_dividends','contracts_capacity','briefing'];
function validISIN(v){return typeof v==='string'&&/^[A-Z]{2}[A-Z0-9]{9}[0-9]$/.test(v)&&[...v.replace(/[A-Z]/g,c=>String(c.charCodeAt(0)-55))].reverse().reduce((s,c,i)=>{const n=Number(c)*(i%2?2:1);return s+(n>9?n-9:n)},0)%10===0;}
function plan(inventory,grid,candidates){
 const frozen=[...inventory.records,...grid.records],ids=new Map(frozen.map(r=>[r.id,r]));
 if(inventory.records.length!==500||grid.records.length!==21||ids.size!==521)throw Error('frozen cohort');
 const seen=new Set(),securities=new Set(),proposals=[];
 for(const c of candidates){
  if(!c||!validISIN(c.isin)||!c.name||!/^https:\/\//.test(c.source)||! /^[A-Z0-9]{4}$/.test(c.mic)||! /^[A-Za-z0-9.]+$/.test(c.symbol)||c.admissionAuthorized!==false||c.executionAuthorized!==false||seen.has(c.id)||securities.has(c.isin))throw Error('invalid or duplicate proposal');
  const old=ids.get(c.id),matches=frozen.filter(r=>r.isin===c.isin&&r.id!==c.id);
  if(matches.length)throw Error('existing security alias requires review');
  if(c.kind==='existing_enrichment'){
    if(!old||old.mic!==c.mic||old.isin&&old.isin!==c.isin)throw Error('existing identity mismatch');
  }else if(c.kind==='new_research_candidate'){
    if(old||c.id!=='grid:'+c.mic+':'+c.symbol)throw Error('new identity collision');
  }else throw Error('unknown proposal kind');
  seen.add(c.id);securities.add(c.isin);
  const row=old?{...old,isin:c.isin,identityStatus:'isin_and_mic'}:{id:c.id,name:c.name,venue:c.venue,group:'research_candidate',mic:c.mic,isin:c.isin,identityStatus:'isin_and_mic',sector:c.sector,priceStatus:'missing',priceDate:null,licensedHistory:false,newsRecords:0,fundamentalsAvailable:false,descriptionAvailable:false,operatingMetricsAvailable:false};
  const routed=build({summary:{listings:1},generated:inventory.generated,records:[row]}).records[0];
  const tasks=[...Object.entries(routed.tasks).map(([kind,step])=>({kind,step})),...extended.map(kind=>({kind,step:'review_evidence_and_eligibility'}))].map(t=>({...t,id:c.id+'|'+t.kind,executionAuthorized:false,collectionAuthorized:false,retentionAuthorized:false,publicationAuthorized:false,state:'hold_for_review'}));
  proposals.push({id:c.id,kind:c.kind,isin:c.isin,priceRoute:routed.priceRoute,priceDate:routed.priceDate,tasks,benchmarkMember:!!old,admissionAuthorized:false});
 }
 return {frozenBenchmark:521,existingEnrichments:proposals.filter(x=>x.benchmarkMember).length,newResearchCandidates:proposals.filter(x=>!x.benchmarkMember).length,proposals,productionAuthorized:false};
}
module.exports={plan};
