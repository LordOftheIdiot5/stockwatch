import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url),N=require('../company-network-v84.js');
const load=p=>JSON.parse(fs.readFileSync(new URL('../data/'+p,import.meta.url),'utf8'));
test('ChemoMetec buyback limits belong to the programme, with one execution mandate',()=>{
 const g=N.graph(load('company-relationships.json'));
 const mandates=g.edges.filter(e=>[e.from,e.to].includes('chemometec')&&[e.from,e.to].includes('danske')&&e.disclosedOn==='2026-10-08');
 assert.equal(mandates.length,1);
 const [e]=mandates;
 assert.deepEqual([e.from,e.to,e.type,e.status],['danske','chemometec','service_contract','reported_contract']);
 assert.equal(e.sourceUrl,'https://chemometec.gcs-web.com/news-releases/news-release-details/initiation-buy-back-programme-0');
 assert.match(e.sourceLocator,/announcement 320/);
 assert.equal(e.endOn,'2027-03-05');
 assert.match(e.conditions,/12 October 2026 to 5 March 2027/);
 assert.match(e.conditions,/limits of 500,000 shares and DKK 100 million/);
 assert.equal(e.amount,null);
 assert.equal(e.actualCashFlow,false);
 assert.equal(e.ownershipPercent,undefined);
});
test('Nordic group disclosures resolve once in both directions with exact registry identities',async()=>{
 const {connectionIndex}=await import('../sw2/company-intelligence.js');
 const links=load('company-relationships.json'), g=N.graph(links);
 const endur='registry:XOSL:BBG000GZMBS5', sleep='registry:XSTO:BBG0118K5KK1';
 const additions=[
  ['notech','entity:NO:957503365','completed_at_disclosure','2026-12-10',/BMO Entreprenør/],
  ['f15-anlaggning','entity:SE:5593660896','completed_at_disclosure','2026-12-15',/BMO Fjell/],
  ['f15-bergteknik','entity:SE:5592843683','completed_at_disclosure','2026-12-15',/BMO Fjell/],
  ['backstrom-anlaggning','entity:SE:5566712872','signed_pending_close','2026-12-18',/competition clearance/],
  ['audiowell','entity:SE:5593361529','reported_ownership','2026-12-22',/81\.8% of Sleep Cycle shares and votes/]
 ];
 // The pinned directory predates admission. Supply only the five signed keys in memory.
 const ids=additions.map(([slug])=>'unlisted:'+slug);
 const companies=load('company-directory-v1.json').companies.filter(c=>!ids.includes(c.id));
 for(const [slug,member] of additions)companies.push({id:'unlisted:'+slug,members:[member],listingIds:[],kind:'unlisted'});
 const index=rows=>connectionIndex(rows,{links},g);
 const network=index(companies);
 for(const [slug,member,status,date,role] of additions){
  const company='unlisted:'+slug,offer=slug==='audiowell';
  const [from,to]=offer?[company,sleep]:[endur,company];
  const node=offer?'audiowell-group':slug;
  assert.equal(g.nodes.get(node).memberId,member);
  assert.equal(g.nodes.get(node).profileId,company);
  const hits=g.edges.filter(e=>e.from===(offer?node:'endur')&&e.to===(offer?'sleep-cycle':node));
  assert.equal(hits.length,1);
  const [edge]=hits;
  assert.equal(edge.status,status);
  assert.equal(edge.disclosedOn,date);
  assert.equal(edge.amount,null);
  assert.equal(edge.actualCashFlow,false);
  assert.equal(edge.ownershipPercent,undefined);
  assert.match(edge.subject+' '+edge.conditions,role);
  if(offer)assert.match(edge.conditions,/SEK 24\.50.*recommended rejection/);
  for(const [id,other,outgoing] of [[from,to,true],[to,from,false]]){
   const rows=network.get(id).filter(e=>e.id===other);
   assert.equal(rows.length,1);
   assert.equal(rows[0].outgoing,outgoing);
   assert.equal(rows[0].url,edge.sourceUrl);
   assert.equal(rows[0].locator,edge.sourceLocator);
   assert.equal(rows[0].at,date);
  }
  const conflict=index([...companies,{id:'unlisted:collision',members:[member],listingIds:[]}]);
  assert.ok(!conflict.get(from).some(e=>e.id===to));
  assert.ok(!conflict.get(to).some(e=>e.id===from));
 }
 const wrong=index(companies.map(c=>c.id===endur?{...c,isin:'NO0000000000'}:c));
 assert.ok(!wrong.get(ids[0]).some(e=>e.id===endur));
});
test('Four unlisted counterparties resolve once and keep their documented roles',()=>{
 const g=N.graph(load('company-relationships.json'));
 const expected=[
 [
  "everllence",
  "unlisted:everllence",
  "entity:DE:HRB22056"
 ],
 [
  "cmhi-jiangsu",
  "unlisted:china-merchants-heavy-industry-jiangsu",
  "entity:CN:91320000064536285P"
 ],
 [
  "byd-storage",
  "unlisted:byd-energy-storage",
  "entity:CN:91440300MA5FLBAH7H"
 ],
 [
  "breker",
  "unlisted:breker-verification-systems",
  "entity:US:3427552"
 ]
];
 for(const [id,profileId,memberId] of expected){
  const matches=[...g.nodes.values()].filter(n=>n.profileId===profileId||n.memberId===memberId);
  assert.deepEqual(matches.map(n=>[n.id,n.profileId,n.memberId]),[[id,profileId,memberId]]);
  assert.equal(matches[0].listingId,null);
 }
 for(const [from,to,status] of [
  ['siemens','breker','signed_pending_close'],['byd-storage','hoegh','reported_cooperation'],
  ['everllence','hoegh','reported_supplier'],['cmhi-jiangsu','hoegh','reported_supplier'],
  ['unicredit','premier-energy','reported_role']
 ]){
  for(const end of [from,to]){
   const hits=N.neighborhood(g,end).edges.filter(e=>e.from===from&&e.to===to);
   assert.equal(hits.length,1);
   assert.equal(hits[0].status,status);
   assert.equal(hits[0].amount,null);
   assert.equal(hits[0].actualCashFlow,false);
   assert.ok(hits[0].sourceLocator);
  }
 }
});
test('Unlisted company profiles navigate in both directions with exact membership',async()=>{
 const {connectionIndex}=await import('../sw2/company-intelligence.js');
 const links=load('company-relationships.json'),g=N.graph(links);
 const targets=['everllence','cmhi-jiangsu','byd-storage','breker'].map(id=>g.nodes.get(id));
 const ids=new Set(targets.map(n=>n.profileId));
 const base=load('company-directory-v1.json').companies.filter(c=>!ids.has(c.id));
 const profiles=targets.map(n=>({id:n.profileId,name:n.name,listingIds:[],members:[n.memberId]}));
 const index=rows=>connectionIndex([...base,...rows],{links},g);
 const active=index(profiles),missing=index(profiles.map(c=>({...c,members:[]})));
 for(const n of targets){
  const issuer=n.id==='breker'?'SIE.DE':'HAUTO.OL';
  const hits=active.get(issuer).filter(r=>r.id===n.profileId);
  assert.equal(hits.length,1,n.id);
  assert.equal(hits[0].outgoing,n.id==='breker');
  assert.ok(active.get(n.profileId).some(r=>r.id===issuer&&r.outgoing!==hits[0].outgoing&&r.url===hits[0].url));
  assert.ok(!missing.get(issuer).some(r=>r.id===n.profileId));
 }
 assert.ok(active.get('UCG.MI').some(r=>r.other==='Premier Energy PLC'&&r.type==='arrangement'&&r.outgoing));
});
test('Issuer disclosures distinguish services from joint initiatives',()=>{
 const g=N.graph(load('company-relationships.json'));
 for(const [key,from,to,day,host] of [
  ['subsea7-equinor-seven-viking-2026','subsea7','equinor','2026-11-26','www.subsea7.com'],
  ['asml-tsmc-photomasks-2026','asml','tsmc','2026-09-08','investor.asml.com'],
  ['mistral-airbus-engineering-2026','mistral-ai','airbus','2026-05-28','mistral.ai']
 ]){
  const e=g.edges.find(row=>row.id===key);
  assert.deepEqual([e.from,e.to,e.disclosedOn,new URL(e.sourceUrl).hostname],[from,to,day,host]);
  assert.equal(e.actualCashFlow,false);
  assert.equal(e.evidenceStatus,'issuer_disclosed');
  if(from==='subsea7'){
   assert.equal(e.type,'service_contract');
   assert.equal(e.status,'award_announced');
   assert.deepEqual(e.amount,{currency:'USD',value:50000000,upperValue:150000000,comparison:'range',basis:'issuer_contract_size_category'});
  }else{
   assert.equal(e.type,'partnership');
   assert.equal(e.status,'announced_collaboration');
   assert.equal(e.amount,null);
  }
 }
});
test('V84 evidence graph preserves exact directions and amount bases',()=>{
 const data=load('company-relationships.json'),g=N.graph(data);
 assert.equal(g.nodes.size,data.entities.length);assert.equal(g.edges.length,data.relationships.length);
 assert.ok(g.nodes.size>=89&&g.edges.length>=83);
 const n=N.neighborhood(g,'spacex');
 assert.equal(n.edges.length,2);
 assert.ok(n.edges.some(e=>e.from==='singulus'&&e.to==='spacex'&&e.type==='supply_contract'&&N.amountLabel(e.amount).startsWith('> EUR 60 m')));
 assert.ok(n.edges.some(e=>e.from==='spacex'&&e.to==='singulus'&&e.type==='financing'));
 assert.equal(N.neighborhood(g,'spacex','all',2).edges.length,3);
 assert.equal(N.neighborhood(g,'spacex','financing').edges.length,1);
 assert.equal(N.entityForListing(data,'XNAS:NVDA'),'nvidia');
 assert.equal(N.entityForListing(data,'ref:XNAS:NVDA'),'nvidia');
 assert.equal(N.entityForListing(data,null),null);
 assert.equal(N.amountLabel(null),'Amount not disclosed');
});
test('V84 never displays review-only, fake cash-flow or malformed evidence',()=>{
 const data=load('company-relationships.json');
 const afterReview=new Date(Date.parse(data.relationships[0].reviewedOn)+86400000).toISOString().slice(0,10);
 for(const change of [{actualCashFlow:true},{evidenceStatus:'review_required'},{sourceUrl:'javascript:alert(1)'},{amount:{value:0,currency:'USD',comparison:'exact_reported',basis:'unknown'}},{disclosedOn:afterReview}]){
  const clone=structuredClone(data);clone.relationships[0]={...clone.relationships[0],...change};const accepted=N.graph(clone).edges;
  assert.equal(accepted.length,data.relationships.length-1);
  assert.ok(!accepted.some(e=>e.id===clone.relationships[0].id));
 }
});
test('V84 local photo attribution and exact listing matching',()=>{
 const d=load('company-image-catalog.json');
 for(const a of d.assets){
  assert.equal(a.status,'imported');assert.ok(fs.existsSync(new URL('../'+a.localAsset,import.meta.url)));
  const html=N.photo(d,a.listing);assert.ok(html.includes(a.localAsset));assert.ok(html.includes(a.license));assert.ok(html.includes('Original photograph'));
 }
 assert.equal(N.photo(d,'unknown'),'');
 const bad=structuredClone(d);bad.assets[0].localAsset='https://example.com/photo.webp';assert.equal(N.photo(bad,bad.assets[0].listing),'');
});
test('US cohort exposes only exact reference identifiers, no quotes',()=>{
 const data=load('us-equity-seed.json');
 assert.equal(data.records.length,50);assert.equal(new Set(data.records.map(r=>r.id)).size,50);
 assert.ok(data.records.every(r=>/^\d{10}$/.test(r.cik)&&r.quoteStatus==='not_connected'&&r.currency==='USD'));
});

test('Expanded contracts preserve upper bounds and prevent syndicate double counting',()=>{
 const data=load('company-relationships.json'),g=N.graph(data);
 const aggregate=g.edges.find(e=>e.id==='coreweave-openai-aggregate');
 assert.ok(N.amountLabel(aggregate.amount).startsWith('Up to USD 22.4 bn'));
 assert.equal(aggregate.history.length,2);
 const financing=N.neighborhood(g,'premier-energy','all',2);
 const measured=financing.edges.filter(e=>e.amount!==null);
 assert.equal(measured.length,1);
 assert.equal(measured[0].amount.value,850000000);
 assert.deepEqual(financing.edges.filter(e=>e.type==='arrangement').map(e=>e.id).sort(),[
  'exim-premier-syndicate-role','unicredit-premier-energy-coordination','unicredit-premier-syndicate-role'
 ]);
 assert.equal(measured[0].id,'syndicate-premier-facility');
 const direct=financing.edges.find(e=>e.id==='unicredit-premier-energy-coordination');
 assert.equal(direct.disclosedOn,'2026-11-17');
 assert.equal(new URL(direct.sourceUrl).hostname,'www.eximbank.ro');
 assert.match(direct.conditions,/commitments and drawdowns are unknown/);
 assert.equal(N.entityForListing(data,'AIR.PA'),'airbus');
});

test('News evidence preserves supplier ranges and avoids premature acquisition completion',()=>{const g=N.graph(load('company-relationships.json'));const dof=g.edges.find(e=>e.id==='dof-amplitude-surf');assert.ok(N.amountLabel(dof.amount).startsWith('USD 50–100 m'));assert.equal(g.edges.find(e=>e.id==='siemens-breker-acquisition').status,'signed_pending_close');assert.equal(N.neighborhood(g,'hoegh').edges.length,6);assert.equal(N.entityForListing(load('company-relationships.json'),'HAUTO.OL'),'hoegh');const bad=load('company-relationships.json');bad.relationships.find(e=>e.id==='dof-amplitude-surf').amount.upperValue=1;assert.equal(N.graph(bad).edges.length,g.edges.length-1);});

test('network rejects a hidden wrapper, restricted endpoints and nested evidence before drawing',()=>{
 const data=load('company-relationships.json');
 for(const patch of [{visibility:'private'},{reviewOnly:true},{approved:false},{compiledOn:'2099-01-01'},{entities:{}}]){
  const g=N.graph({...data,...patch});
  assert.equal(g.nodes.size+g.edges.length,0);
 }
 for(const change of [{reviewState:'rejected'},{publishable:false},{pending:true},{metadata:{private:true}}]){
  const d=structuredClone(data);
  Object.assign(d.entities.find(e=>e.id==='abb'),change);
  const g=N.graph(d);
  assert.equal(g.nodes.has('abb'),false);
  assert.ok(g.edges.every(e=>e.from!=='abb'&&e.to!=='abb'));
 }
 for(const key of ['amount','history','historyAmount','quantity']){
  const d=structuredClone(data);
  const e=d.relationships.find(x=>key==='quantity'?x.operatingQuantity:x.history&&x.amount);
  const nested={amount:e.amount,history:e.history?.[0],historyAmount:e.history?.[0].amount,quantity:e.operatingQuantity};
  nested[key].reviewOnly=true;
  assert.ok(!N.graph(d).edges.includes(e));
 }
});
test('network quarantines both sides of duplicate node and disclosure IDs regardless of input order',()=>{
 for(const first of [true,false]){
  const d=load('company-relationships.json');
  const edge=d.relationships.find(e=>e.from==='investor'&&e.to==='abb');
  d.relationships[first?'unshift':'push']({...edge,private:true});
  assert.ok(!N.graph(d).edges.some(e=>e.id===edge.id));
  const party=d.entities.find(n=>n.id==='abb');
  d.entities[first?'unshift':'push']({...party,private:true});
  assert.ok(!N.graph(d).nodes.has(party.id));
  assert.equal(N.entityForListing(d,party.listingId),null);
 }
});
test('dated historical stakes require a compatible type, share basis, source and exact title',()=>{
 const d=load('company-relationships.json');
 const stake=d.relationships.find(e=>e.from==='investor'&&e.to==='abb');
 for(const patch of [{id:[]},{id:'  '},{type:'supplies'},{status:'pending'},{type:['equity_investment']},
   {sourceUrl:[stake.sourceUrl]},{holderRoleSourceUrl:'https://example.test/other'},
   {subject:' '},{sourceLocator:' '},{ownershipPercent:0},{eventOn:'2026-02-31'},
   {eventOn:'2099-01-01'},{basis:'voting_rights'},{review:{approved:false}},{evidence:{visibility:'private'}}]){
  assert.equal(N.graph({...d,relationships:[{...stake,...patch}]}).edges.length,0,JSON.stringify(patch));
 }
 assert.ok(N.graph(d).edges.some(e=>e.id==='lkab-to-reetec-2022-11-08'&&!e.ownershipPercent));
});

test('One Arctic Fish facility across four lenders and one threshold for both VARD ships',()=>{
 const links=load('company-relationships.json'),g=N.graph(links);
 assert.equal(g.edges.length,links.relationships.length);
 const fish=N.neighborhood(g,'arctic-fish','financing',1).edges.filter(e=>e.sourceUrl.endsWith('/689832'));
 assert.equal(fish.length,5);
 assert.deepEqual(fish.filter(e=>e.amount).map(e=>[e.from,e.amount.currency,e.amount.value,e.amount.basis]),
   [['arctic-fish-lenders-2026','EUR',200000000,'total_syndicated_facility']]);
 assert.deepEqual(fish.filter(e=>!e.amount).map(e=>e.from).sort(),['danske','dnb','nordea','rabobank']);
 assert.ok(fish.every(e=>e.to==='arctic-fish'&&e.conditions.includes('Arctic Fish ehf.')&&!e.actualCashFlow));
 const ships=g.edges.filter(e=>e.sourceUrl.includes('vard.com/press-releases/vard-and-nct-offshore'));
 assert.equal(ships.length,2);
 const order=ships.find(e=>e.from==='vard'&&e.to==='nct-offshore');
 assert.deepEqual(order.amount,{currency:'EUR',value:300000000,comparison:'greater_than',basis:'total_contract_value'});
 assert.match(order.conditions,/subject to conditions/);
 const group=ships.find(e=>e.from==='fincantieri'&&e.to==='vard');
 assert.equal(group.amount,null);
 assert.equal(group.ownershipPercent,undefined);
 assert.ok(ships.every(e=>!e.actualCashFlow));
});
test('Commercial evidence preserves intermediaries, unexercised options and conditional closing',()=>{
 const g=N.graph(load('company-relationships.json'));
 const get=(from,to)=>g.edges.find(e=>e.from===from&&e.to===to);
 assert.match(get('dof','taqa-bratani').conditions,/DOF Subsea UK Limited/);
 assert.match(get('aker-solutions','equinor').conditions,/remains an option/);
 assert.equal(get('prysmian','deca-cables').status,'signed_pending_close');
 assert.equal(get('prysmian','deca-cables').ownershipPercent,undefined);
 assert.match(get('exotec','decathlon').conditions,/seven sites/);
 assert.equal(get('mycronic','viscom').type,'partnership');
 assert.equal(get('resonac','infineon').type,'supply_contract');
});
