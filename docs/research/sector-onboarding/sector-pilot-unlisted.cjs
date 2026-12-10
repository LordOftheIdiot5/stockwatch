'use strict';
const {plan:listedPlan}=require('./sector-pilot.cjs');
const {build}=require('../../../scripts/listing_enrichment_queue.cjs');
const extra=['issuer_identity','corporate_actions','earnings_dividends','contracts_capacity','briefing'];
const flags={admissionAuthorized:false,executionAuthorized:false,collectionAuthorized:false,retentionAuthorized:false,publicationAuthorized:false};
const validOrg=n=>typeof n==='string'&&/^\d{9}$/.test(n)&&(()=>{const s=[3,2,7,6,5,4,3,2].reduce((a,w,i)=>a+w*Number(n[i]),0);const x=(11-s%11)%11;return x!==10&&x===Number(n[8]);})();
function extend(inventory,grid,listed,unlisted){
 const known=[...inventory.records,...grid.records],allIds=new Set(),venues=new Set();
 for(const c of listed){
  const key=c.mic+':'+c.symbol.toUpperCase();
  if(venues.has(key)||allIds.has(c.id))throw Error('duplicate proposed venue symbol');
  venues.add(key);allIds.add(c.id);
  const collisions=known.filter(r=>r.id!==c.id&&r.mic===c.mic&&[r.symbol,r.ticker,r.id?.split(':').at(-1),r.id?.split('.')[0]].some(s=>typeof s==='string'&&s.toUpperCase()===c.symbol.toUpperCase()));
  if(collisions.length)throw Error('existing venue symbol requires review');
 }
 const result=listedPlan(inventory,grid,listed);
 const orgs=new Set();
 for(const c of unlisted){
  if(c?.kind!=='unlisted_research_candidate'||c.country!=='NO'||!validOrg(c.registrationNumber)||c.id!=='org:NO:'+c.registrationNumber||allIds.has(c.id)||orgs.has(c.registrationNumber)||typeof c.name!=='string'||!c.name.trim()||c.mic!==null||c.isin!==null||c.symbol!==null||c.admissionAuthorized!==false||c.executionAuthorized!==false||typeof c.source!=='string'||c.source!=='https://virksomhet.brreg.no/'+(c.source.includes('/en/')?'en':'nb')+'/oppslag/enheter/'+c.registrationNumber)throw Error('invalid unlisted identity');
  if(known.some(r=>r.id===c.id||r.registrationNumber===c.registrationNumber))throw Error('existing organization requires enrichment');
  allIds.add(c.id);orgs.add(c.registrationNumber);
  const routed=build({summary:{listings:1},generated:inventory.generated,records:[{id:c.id,name:c.name,venue:null,group:'unlisted_research',mic:null,isin:null,identityStatus:'registry_reference',priceStatus:'missing',priceDate:null,licensedHistory:false,newsRecords:0,fundamentalsAvailable:false,sector:c.sector,descriptionAvailable:false,operatingMetricsAvailable:false}]}).records[0];
  const notApplicable=new Set(['price','historical_prices','corporate_actions','earnings_dividends']);
  const tasks=[...Object.entries(routed.tasks).map(([kind,step])=>({kind,step})),...extra.map(kind=>({kind,step:'review_evidence_and_eligibility'}))].map(t=>({...t,id:c.id+'|'+t.kind,step:notApplicable.has(t.kind)?'not_applicable_no_public_listing':t.kind==='identity'?'review_legal_registry_reference':t.step,state:notApplicable.has(t.kind)?'not_applicable':'hold_for_review',...flags}));
  result.proposals.push({id:c.id,kind:c.kind,registrationNumber:c.registrationNumber,isin:null,priceRoute:null,priceDate:null,tasks,benchmarkMember:false,admissionAuthorized:false});
 }
 result.newResearchCandidates=listed.filter(x=>x.kind==='new_research_candidate').length;
 result.unlistedResearchCandidates=unlisted.length;
 result.proposals=result.proposals.sort((a,b)=>a.id.localeCompare(b.id));
 result.taskSlots=result.proposals.flatMap(x=>x.tasks).length;
 result.heldTasks=result.proposals.flatMap(x=>x.tasks).filter(x=>x.state==='hold_for_review').length;
 result.notApplicableTasks=result.proposals.flatMap(x=>x.tasks).filter(x=>x.state==='not_applicable').length;
 return result;
}
module.exports={extend,validOrg};
