import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {arrivals} from '../sw2/company-arrivals.js';
import {connections,holderRows} from '../sw2/company-intelligence.js';
import {universe,companyIndex} from '../sw2/common-v2.js';
const read=path=>JSON.parse(readFileSync(new URL('../data/'+path+'.json',import.meta.url)));
const issuersV1=read('company-directory-v1'),onboard=read('onboarding-registry');
const companies=issuersV1.companies;
test('pending flags override a disclosed status before any ownership projection',()=>{
  const abb=companies.find(c=>c.listingIds.includes('ref:XSTO:ABB'));
  const current=graph(links);
  assert.ok(holderRows(connections(abb,companies,{},current)).length);
  for(const flag of ['candidate','reviewRequired']){
    const mark=e=>({...e,[flag]:true});
    const flagged=graph({...links,relationships:links.relationships.map(mark)});
    assert.equal(flagged.edges.length,0);
    const bypass={...current,edges:current.edges.map(mark)};
    assert.deepEqual(connections(abb,companies,{},bypass),[]);
    assert.deepEqual(holderRows(connections(abb,companies,{},flagged)),[]);
  }
});
test('reviewed historical holdings include Investor AB and exclude transactions',()=>{
  const abb=companies.find(c=>c.listingIds.includes('ref:XSTO:ABB'));
  const all=connections(abb,companies,{owners},graph(links));
  const stake=holderRows(all).find(r=>r.other==='Investor AB');
  assert.equal(stake.percent,14.6);
  assert.equal(stake.asOf,'2026-09-30');
  for(const patch of [{status:'completed at disclosure'},{eventOn:'2026-10-01'},{ownershipPercent:20},{outgoing:true}])
    assert.deepEqual(holderRows([{...stake,...patch}]),[]);
});
test('ownership uses only sourced incoming stakes, with no summing or latest-date conflicts',()=>{
  const list=connections(companies.find(c=>c.id==='WAWI.OL'),companies,{owners},graph(links));
  const [r]=holderRows(list);
  assert.equal(r.percent,37.04);
  assert.equal(r.asOf,'2026-10');
  assert.match(r.other,/Wilhelmsen/);
  const old={...r,title:'37.9% as of 2026-09-30'};
  assert.deepEqual(holderRows([old,r,r]).map(x=>x.percent),[37.04]);
  assert.equal(holderRows([r,{...r,title:'30% as of 2026-10'}]).length,0);
  assert.equal(holderRows([r,{...r,id:'another',other:'Other',title:'82% as of 2026-09-30'}]).length,2);
  for(const patch of [{outgoing:true},{review:true},{type:'equity investment'},{candidate:true},{locator:''},
    {url:'javascript:void(0)'},{title:'101% as of 2026-09'},{title:'4% as of 2026-02-31'},{title:'4% as of 2030-01'}])
    assert.deepEqual(holderRows([{...r,...patch}]),[]);
});
const {graph}=createRequire(import.meta.url)('../company-network-v84.js');
const links=read('company-relationships'),owners=read('issuer-investments');

test('Danske Bank and ChemoMetec show the same sourced service in opposite directions',()=>{
  const bank='ref:XCSE:DANSKE',issuer='registry:XCSE:BBG000R59D46';
  const g=graph(links);
  const rows=(id,other,all=companies)=>connections(all.find(c=>c.id===id),all,{links},g)
    .filter(r=>r.id===other&&r.at==='2026-10-08');
  const sent=rows(bank,issuer),received=rows(issuer,bank);
  assert.deepEqual(sent.map(r=>r.outgoing),[true]);
  assert.deepEqual(received.map(r=>r.outgoing),[false]);
  for(const [row] of [sent,received]){
    assert.equal(row.kind,'service_contract');
    assert.match(row.title,/Lead manager/);
    assert.match(row.locator,/announcement 320/);
    assert.equal(row.url,sent[0].url);
    assert.deepEqual(holderRows([row]),[]);
  }
  const conflict=companies.map(c=>c.id===issuer?{...c,isin:'DK0000000000'}:c);
  assert.deepEqual(rows(bank,issuer,conflict),[]);
  assert.deepEqual(rows(issuer,bank,conflict),[]);
});
test('Nekkar disclosed full ownership of FiiZK, with exact issuer identities in both directions',()=>{
  const parent={id:'NKR.OL',name:'Nekkar ASA',members:['listing:XOSL:NKR'],listingIds:['NKR.OL'],isin:'NO0003049405'};
  const child={id:'unlisted:fiizk',name:'FiiZK AS',members:['entity:NO:929706633'],listingIds:[]};
  const g=graph(links);
  const rows=links.relationships.filter(r=>r.from==='nekkar'&&r.to==='fiizk');
  assert.equal(rows.length,1);
  const [edge]=rows;
  assert.equal(edge.sourceUrl,'https://kommunikasjon.ntb.no/announcement/19131083?lang=en&publisherId=17847326');
  assert.equal(edge.ownershipBasis,'share_capital');
  assert.equal(edge.actualCashFlow,false);
  const idx=maps.connectionIndex([parent,child],{links},g);
  const summary=rows=>rows.map(r=>[r.id,r.percent,r.asOf,r.at]);
  assert.deepEqual(summary(holderRows(idx.get(parent.id),true)),[[child.id,100,'2026-11-05','2026-11-05']]);
  assert.deepEqual(summary(holderRows(idx.get(child.id))),[[parent.id,100,'2026-11-05','2026-11-05']]);
  assert.deepEqual(holderRows(idx.get(parent.id)),[]);
  assert.deepEqual(holderRows(idx.get(child.id),true),[]);
  const resolve=(rows,id)=>maps.issuerResolver(rows).resolve(g.nodes.get(id));
  assert.equal(resolve([parent,{...parent,id:'shadow'}],'nekkar'),undefined);
  assert.equal(resolve([{...parent,isin:'NO0000000000'}],'nekkar'),undefined);
  assert.equal(resolve([{...child,members:['entity:NO:000000000']}],'fiizk'),undefined);
  assert.equal(resolve([child,{...child,id:'shadow'}],'fiizk'),undefined);
  for(const patch of [{votingPercent:100},{ownershipBasis:'voting_rights'}]){
    const rejected=graph({...links,relationships:[{...edge,...patch}]});
    assert.deepEqual(holderRows(connections(child,[parent,child],{},rejected)),[]);
  }
});

test('issuer holdings follow every mapped class once and never use an issuance as a stake',()=>{
  const idx=maps.connectionIndex(companies,{links,owners},graph(links));
  const resolve=maps.issuerResolver(companies);
  const a=resolve.lookup('ref:XSTO:ERIC A'),b=resolve.lookup('ref:XSTO:ERIC B');
  assert.equal(a.id,b.id);
  const rows=holderRows(idx.get(a.id));
  assert.deepEqual(rows.map(r=>[r.percent,r.asOf,r.at]),[[9.9,'2026-09-30','2026-10-16'],[2.6,'2026-09-30','2026-10-07']]);
  assert.equal(rows[0].id,'INVE-B.ST');
  assert.equal(holderRows(idx.get('INVE-B.ST'),true).filter(x=>x.id===a.id).length,1);
  assert.equal(holderRows(idx.get('ref:XHEL:NOKIA')).some(r=>r.id==='NVDA'),false);
  assert.equal(holderRows(idx.get('unlisted:reetec')).length,0);
  assert.equal(holderRows(idx.get('NHY.OL'),true).some(r=>r.other==='Hydro Energi AS'),false);
  const unmatched=holderRows(connections(a,[a],{},graph(links)));
  assert.equal(unmatched.length,2);
  assert.ok(unmatched.every(r=>!r.id));
  const collision={id:'shadow',listingIds:['INVE-B.ST']};
  const shadow=connections(a,[a,...companies.filter(c=>c.id==='INVE-B.ST'),collision],{},graph(links));
  assert.equal(holderRows(shadow).find(r=>r.other==='Investor AB').id,undefined);
});

test('roles require a cited capacity and conflicting or restricted records never become a shareholder chart',()=>{
  const abb=companies.find(c=>c.id==='ref:XSTO:ABB');
  const item=links.relationships.find(x=>x.from==='investor'&&x.to==='abb');
  const check=(...patches)=>{
    const g=graph({...links,relationships:patches.map((patch,i)=>({...item,id:'sample-'+i,...patch}))});
    return holderRows(connections(abb,companies,{},g));
  };
  assert.equal(check({holderRole:'fund'})[0].capacity,undefined);
  assert.equal(check({holderRole:'unknown',holderRoleLocator:'Note 2'})[0].capacity,undefined);
  for(const [role,label] of [['nominee',/^Nominee/],['custodian',/^Custodian/],['beneficial_owner',/^Reported beneficial/],['fund',/^Named investment fund/]]){
    const row=check({holderRole:role,holderRoleLocator:'Note 2'})[0];
    assert.match(row.capacity,label);
    assert.equal(row.capacityLocator,'Note 2');
  }
  assert.deepEqual(check({holderRole:'custodian',holderRoleLocator:'p.1'},{holderRole:'beneficial_owner',holderRoleLocator:'p.2'}),[]);
  for(const patch of [{ownershipBasis:'voting_rights'},{shareClass:'B'},{classId:'A'},{pending:true},
    {privateLead:true},{approved:false},{restricted:true},{public:false},{reviewed:false},{unverified:true},{visibility:'private'}])
    assert.deepEqual(check(patch),[]);
});

test('conflicting month and day ownership reports do not silently select a preferred class, date or percentage',()=>{
  const doc=structuredClone(owners),inv=doc.owners[0].investments.find(x=>x.targetTicker==='WAWI.OL');
  const newest=inv.ownership.find(x=>x.asOf==='2026-10');
  const issuer=companies.find(c=>c.id===inv.targetTicker);
  for(const patch of [{asOf:'2026-10-01',precision:'day',percent:38},{basis:'voting_rights'},
    {percent:30,publishedOn:'2026-11-06'},{holderRole:'nominee',holderRoleLocator:'Note 1'}]){
    inv.ownership=[newest,{...newest,...patch}];
    assert.deepEqual(holderRows(connections(issuer,companies,{owners:doc},null)),[]);
  }
});

test('ownership coverage is partial without either feed or with invalid, pending, or private input',()=>{
  const ready=d=>maps.ownershipSourcesReady(d,graph(links),companies);
  assert.equal(ready({owners,links}),true);
  for(const partial of [{owners},{links},{owners,links:{...links,relationships:null}},{owners:{...owners,private:true},links},
    {owners,links:{...links,reviewOnly:true}},{owners:{...owners,owners:[]},links}]){
    assert.equal(ready(partial),false);
  }
  for(const evidence of ['party','edge','owner','investment','receipt']){
    const d=structuredClone({owners,links});
    const owner=d.owners.owners[0],investment=owner.investments[0];
    const record={party:d.links.entities[0],edge:d.links.relationships[0],owner,investment,receipt:investment.ownership[0]}[evidence];
    record.needsReview=true;
    assert.equal(ready(d),false);
    if(evidence==='receipt')assert.deepEqual(holderRows(maps.connectionIndex(companies,d,graph(d.links)).get(investment.targetTicker)),[]);
  }
});

test('only active companies with real dates in this release are new for 30 days',()=>{
  const [a,b,c]=companies;
  const now=Date.parse('2026-12-16T00:00:00Z');
  const history={schema:1,generation:onboard.generation,payloadHash:onboard.payloadHash,
    addedAt:{[a.id]:'2026-11-16T00:00:01Z',[b.id]:'2026-11-16T00:00:00Z',[c.id]:'2027-01-01T00:00:00Z',
      GHOST:'2026-12-01T00:00:00Z'}};
  const data={issuersV1,onboard,history};
  assert.deepEqual([...arrivals(data,now).keys()],[a.id]);
  assert.equal(arrivals(data,now+1000).size,0);
  assert.equal(arrivals({...data,history:{...history,generation:0}},now),null);
  assert.equal(arrivals({...data,history:{...history,payloadHash:'wrong'}},now),null);
});
test('directional map requires a reviewed disclosure and an exact identifier',()=>{
  const nv=companies.find(c=>c.id==='NVDA');
  const list=connections(nv,companies,{owners},graph(links));
  assert.ok(list.some(x=>x.id==='CRWV'));
  assert.ok(list.some(x=>!x.outgoing&&x.type==='supplies'));
  assert.ok(list.every(x=>x.url.startsWith('https://')));
  const other={...nv,id:'DIFFERENT',members:[],listingIds:['DIFFERENT']};
  assert.deepEqual(connections(other,[other],{owners},graph(links)),[]);
  for(const patch of [{evidenceStatus:'review_candidate'},{sourceUrl:'javascript:void(0)'},{actualCashFlow:true}]){
    const altered={...links,relationships:links.relationships.map(x=>({...x,...patch}))};
    assert.deepEqual(connections(nv,companies,{owners},graph(altered)),[]);
  }
  const investment=connections(companies.find(c=>c.id==='WAWI.OL'),companies,{owners},graph(links));
  assert.ok(investment.some(r=>r.type==='reported ownership'&&!r.outgoing));
});
test('a later generation projects once to Stocks, New companies and main directory without a price',()=>{
  const generation=onboard.generation+1, coverage={...onboard.companyCoverage,generation};
  coverage.listed++;coverage.total++;
  const addition={id:'FIXTURE',kind:'listed',listingIds:['FIXTURE'],members:['listing:XNAS:FIXTURE'],
    name:'Local fixture',sector:'Example',mic:'XNAS',aliases:[]};
  const now='2026-12-16T11:00:00Z';
  const d={issuersV1:{...issuersV1,generation,coverage,companies:[...companies,addition]},
    onboard:{...onboard,generation,companyCoverage:coverage},
    history:{schema:1,generation,payloadHash:onboard.payloadHash,addedAt:{FIXTURE:now}}};
  assert.equal(companyIndex(d).length,companies.length+1);
  const rows=universe(d,true);
  const matches=rows.filter(x=>x.id==='FIXTURE');
  assert.equal(matches.length,1);assert.equal(matches[0].sector,'Example');assert.equal(matches[0].c,null);
  assert.ok(arrivals(d,Date.parse(now)).has('FIXTURE'));
  assert.equal(new Set(rows.map(r=>r.issuer.id)).size,companies.length+1);
  assert.ok(rows.filter(r=>r.kind==='unlisted').every(u=>!u.c&&!u.ms));
});

import * as maps from '../sw2/company-intelligence.js';
const inputs={owners,links,gridRegistry:read('grid-evidence-registry-v1'),subsidiaries:read('ownership-pilot-v1')};
test('both endpoints, one issuer per share group, and no inferred customer',()=>{
  const idx=maps.connectionIndex(companies,inputs,graph(links));
  assert.equal(idx.size,companies.length);
  for(const [a,b] of [['000660.KS','NVDA'],['005930.KS','NVDA'],['2330.TW','NVDA'],
    ['NVDA','ref:XHEL:NOKIA'],['ref:XOSL:KMAR','HAUTO.OL'],['IFX.DE','grid:XNYS:VRT'],
    ['grid:XZAG:KOEI','grid:XZAG:KODT'],['WWI.OL','REACH.OL']]){
    assert.ok(idx.get(a).some(e=>e.outgoing&&e.id===b),a);
    assert.ok(idx.get(b).some(e=>!e.outgoing&&e.id===a),b);
  }
  assert.equal(idx.get('grid:XZAG:KOEI').filter(e=>e.id==='grid:XZAG:KODT').length,1);
  assert.ok(idx.get('NHY.OL').some(e=>e.other==='Hydro Energi AS'));
  assert.ok(idx.get('grid:XTKS:6501').some(e=>e.other==='Hitachi Energy'));
  assert.ok(!idx.get('SKA-B.ST').some(e=>e.other.includes('Fastpartner')),'a similarly named subsidiary must not map to the parent');
  for(const [id,rows] of idx)for(const e of rows)if(e.id){
    assert.notEqual(e.id,id);
    assert.ok(idx.get(e.id).some(r=>r.id===id&&r.outgoing!==e.outgoing&&r.url===e.url&&r.title===e.title));
  }
});
test('new listed and unlisted profiles resolve reviewed evidence, including reverse links, and disappear on pause',()=>{
  const a={id:'AAA',kind:'listed',listingIds:['AAA','BBB'],members:['listing:XOSL:ABCD'],name:'Fixture'},
    b={id:'unlisted:example',kind:'unlisted',listingIds:[],members:['entity:NO:000000009'],name:'Private fixture'};
  const g=graph({...links,entities:[{id:'one',name:a.name,listingId:'XOSL:ABCD'},{id:'two',name:b.name,memberId:b.members[0]}],
    relationships:[{...links.relationships[0],from:'one',to:'two'}]});
  const run=cs=>maps.connectionIndex(cs,{},g);
  assert.equal(run([a]).get(a.id)[0].id,undefined);
  for(let i=0;i<2;i++){
    const idx=run([a,b]);
    assert.equal(idx.get(a.id).length,1);assert.equal(idx.get(a.id)[0].id,b.id);
    assert.equal(idx.get(b.id)[0].id,a.id);
  }
  const collision={...a,id:'CCC',listingIds:['CCC']};
  const idx=run([a,b,collision]);
  assert.deepEqual(idx.get(a.id),[]);assert.deepEqual(idx.get(collision.id),[]);
  assert.equal(idx.get(b.id)[0].id,undefined);
  assert.deepEqual([...run([b]).keys()],[b.id]);
  assert.equal(run([b]).get(b.id)[0].id,undefined);
});
test('invalid chronology, review-only ownership, conflicting and zero stakes are not current links',()=>{
  const data=structuredClone(owners),inv=data.owners[0].investments[0],base=inv.ownership[0];
  const testRows=ownership=>{
    inv.ownership=ownership;
    return connections(companies.find(x=>x.id===inv.targetTicker),companies,{owners:data},null);
  };
  for(const patch of [{asOf:'2025-02-31'},{asOf:'2099-12-01'},{publishedOn:'2026-09-01'},
    {status:'review_required'},{percent:0},{percent:101},{sourceUrl:'http://example.test'},
    {precision:'unknown'},{sourceLocator:''},{sourceUrl:'https://example.test'}])
    assert.deepEqual(testRows([{...base,...patch}]),[]);
  assert.deepEqual(testRows([base,{...base,percent:10}]),[]);
  assert.equal(testRows([base,base]).length,1);
});
test('a changed registry never reuses prior archive topics or shared references',async()=>{
  const {evidence}=await import('../sw2/issuer-v1.js');
  const issuer=companies[0],u={issuer,id:issuer.id};
  const history={schema:1,generation:onboard.generation,payloadHash:onboard.payloadHash,
    periods:{[issuer.id]:{}},research:{[issuer.id]:{topics:{Contracts:1},shared:[]}}};
  assert.equal(evidence(u,{history,onboard}).research.topics.Contracts,1);
  assert.equal(evidence(u,{history:{...history,generation:history.generation-1},onboard}).research,null);
  assert.equal(evidence(u,{history:{...history,payloadHash:'wrong'},onboard}).research,null);
});

test('dated holdings, historic partnerships and unlisted companies retain evidence and scope',()=>{
  const idx=maps.connectionIndex(companies,inputs,graph(links));
  const stake=idx.get('INVE-B.ST').find(e=>e.id==='ref:XSTO:ABB');
  assert.match(stake.title,/14.6%.*2026-09-30/);
  assert.equal(stake.at,'2026-10-16');
  assert.match(stake.url,/investorab.com.*#page=4/);
  assert.ok(idx.get('unlisted:mistral').some(e=>e.id==='ASML.AS'&&!e.outgoing));
  assert.ok(idx.get('unlisted:agile').some(e=>e.id==='grid:XTKS:6501'));
  const joint=idx.get('ref:XOSL:DNB').filter(e=>e.other.includes('joint venture'));
  assert.equal(joint.length,1);assert.equal(joint[0].id,undefined);
  assert.equal(idx.get('ref:XOSL:DNB').some(e=>e.id==='ref:XCSE:DANSKE'),false);
});
test('source leads use qualifying records only and never become a supplied product',()=>{
  const base={category:'Contracts',published:'2025-03-12',url:'https://example.test/one',identityTier:'named_reference'};
  const examples=[base,{...base,url:'https://example.test/two',identityTier:'issuer_verified'}];
  for(const patch of [{identityTier:'review_candidate'},{routine:true},{duplicate:true},{published:'2099-12-01'},{url:'http://example.test'},{category:'General'}])
    assert.deepEqual(maps.researchLeads([{...base,...patch}]),[]);
  const list=maps.researchLeads([...examples,base]);
  assert.equal(list.length,2);
  assert.equal(list[0].identityTier,'issuer_verified');
  assert.equal(list[1].identityTier,'named_reference');
  assert.equal(list[0].outgoing,undefined);
});
test('the evidence graph finds a company through a selected share class or directory member',()=>{
  const {lookup,resolve}=maps.issuerResolver(companies);
  for(const [ticker,key] of [['000660.KS','sk-hynix'],['unlisted:mistral','mistral-ai'],['INVE-B.ST','investor']]){
    const node=links.entities.find(n=>n.id===key);
    assert.ok(node,key);
    assert.equal(resolve(node)?.id,ticker);
    assert.equal(lookup(ticker)?.id,ticker);
    assert.equal(resolve({...node,isin:'wrong'}),undefined);
  }
  assert.equal(lookup('ref:XSTO:ATCO B')?.id,'ref:XSTO:ATCO A');
  assert.equal(lookup('WWI.OL','NVDA'),undefined);
});
test('joint ventures open their evidence graph without creating extra bilateral links',()=>{
  const idx=maps.connectionIndex(companies,inputs,graph(links));
  const shell=idx.get('ref:XLON:SHEL');
  assert.ok(shell.some(e=>e.entity==='northern-lights'&&!e.id));
  assert.ok(!shell.some(e=>e.id==='ref:XPAR:TTE'));
  assert.ok(idx.get('ref:XOSL:MOWI').some(e=>e.id==='AFISH.OL'&&e.title.includes('51.28%')));
  assert.ok(idx.get('YAR.OL').filter(e=>e.kind==='financing'&&e.at==='2025-03-20').length===4);
  assert.ok(idx.get('grid:XNYS:ETN').some(e=>e.id==='NVDA'&&e.kind==='partnership'));
  assert.ok(idx.get('unlisted:bane-nor-sf').some(e=>e.id==='registry:XOSL:BBG008NN03P2'));
  assert.ok(idx.get('FCX').every(e=>e.id!=='AHR.XTSX'));
  assert.ok(idx.get('FCX').some(e=>e.entity==='freeport-canada'));
});
test('project suppliers connect to their disclosed party and retain award conditions',()=>{
  const idx=maps.connectionIndex(companies,inputs,graph(links));
  const wind=idx.get('VWS.CO').find(e=>e.id==='ref:XETR:RWE');
  assert.match(wind.detail,/investment decision/);
  assert.equal(wind.kind,'supply_contract');
  assert.ok(idx.get('034020.KS').some(e=>e.id==='DSPW.PR'&&e.kind==='equity_investment'));
  assert.ok(idx.get('DSPW.PR').some(e=>e.id==='CEZ.PR'&&e.kind==='supply_contract'));
  assert.ok(!idx.get('034020.KS').some(e=>e.id==='CEZ.PR'));
  const civil=idx.get('unlisted:consto');
  assert.ok(civil.some(e=>e.other==='Aibel AS'&&!e.id));
  assert.ok(!civil.some(e=>e.id==='ref:XOSL:EQNR'));
});

test('the 2021 Cadeler disclosure links both current profiles after the Oslo ticker change',()=>{
  // The directory in #608 replaced CADLR.OL. A reused old symbol must not
  // inherit the contract, even if it is later assigned to another company.
  const current={id:'CDLR.OL',listingIds:['CDLR.OL']};
  const retired={id:'CADLR.OL',listingIds:['CADLR.OL']};
  const buyer=companies.find(c=>c.id==='ORSTED.CO');
  const directory=[current,retired,buyer];
  const evidence=links.relationships.find(e=>e.id==='cadeler-to-orsted-2021-11-11');
  assert.equal(evidence.disclosedOn,'2021-11-11');
  const edges=c=>connections(c,directory,{},graph(links)).filter(e=>e.url===evidence.sourceUrl);
  const direction=c=>edges(c).map(e=>[e.id,e.outgoing,e.at,e.kind]);
  assert.deepEqual(direction(current),[[buyer.id,true,'2021-11-11','service_contract']]);
  assert.deepEqual(direction(buyer),[[current.id,false,'2021-11-11','service_contract']]);
  assert.deepEqual(edges(retired),[]);
});

test('the public directory replays only the dated stakes, without totals or inferred roles',()=>{
  const g=graph(links),network=maps.connectionIndex(companies,inputs,g);
  const incoming=[...network].map(([id,list])=>[id,holderRows(list)]).filter(([,r])=>r.length);
  const rows=incoming.flatMap(([,r])=>r);
  assert.deepEqual([g.nodes.size,g.edges.length],[links.entities.length,links.relationships.length]);
  assert.ok(incoming.length>=30&&rows.length>=36&&new Set(rows.map(r=>r.other)).size>=8);
  assert.ok(rows.filter(r=>r.kind==='equity_investment').length>=34);
  for(const id of ['REACH.OL','WAWI.OL']){
    assert.ok(holderRows(network.get(id)).some(r=>!r.kind&&r.id==='WWI.OL'));
  }
  assert.ok(rows.every(r=>r.asOf<=r.at&&r.locator&&r.url.startsWith('https://')));
  // Replay those same public positions with capacity fields absent. Names,
  // percentages and addresses alone can never justify an ownership role.
  const unlabelled=structuredClone(inputs);
  const receipts=unlabelled.owners.owners.flatMap(o=>o.investments.flatMap(i=>i.ownership));
  for(const record of [...unlabelled.links.relationships,...receipts]){
    delete record.holderRole;delete record.holderRoleLocator;delete record.holderRoleSourceUrl;
  }
  const fallback=maps.connectionIndex(companies,unlabelled,graph(unlabelled.links));
  const uncited=[...fallback.values()].flatMap(list=>holderRows(list));
  assert.ok(uncited.length>=36&&uncited.every(r=>!r.capacity&&!r.capacityLocator));
  for(const [id,rr] of incoming){
    const c=companies.find(x=>x.id===id);
    const {map}=maps.intelligence({...c,issuer:c},companies,{network,completeOwnership:true,completeNetwork:true},
      {links:network.get(id),ops:[],events:[]},[]);
    assert.equal(map.match(/class="cp-stake"/g)?.length,rr.length);
    if(rr.some(r=>!r.capacity))assert.match(map,/role unspecified/);
    assert.match(map,/Separate disclosures can overlap/);
    assert.equal(map.includes('reported interest · basis unspecified'),rr.some(r=>!r.kind));
    for(const r of rr){
      assert.ok(map.includes('<time>'+r.asOf+'</time>'));
      assert.ok(map.includes('Disclosed '+r.at));
    }
  }
});
test('pre-filtered copies, modified graphs and duplicate receipts cannot rescue a private ownership edge',()=>{
  const d=structuredClone(links),abb=companies.find(x=>x.id==='ref:XSTO:ABB');
  const item=d.relationships.find(e=>e.to==='abb'&&e.from==='investor');
  const before=graph(d);
  const read=g=>holderRows(connections(abb,companies,{links:d},g));
  assert.equal(read(before).length,1);
  assert.deepEqual(read({...before,edges:before.edges.map(e=>({...e,reviewOnly:true}))}),[]);
  d.relationships.push({...item,private:true});
  assert.deepEqual(read(before),[]);
  assert.equal(maps.ownershipSourcesReady({links:d,owners},before,companies),false);
  d.relationships.pop();
  item.rights={approved:false};
  assert.deepEqual(read(before),[]);
});
test('named roles are bound to the exact disclosure and cannot be injected into holderRows',()=>{
  const abb=companies.find(c=>c.id==='ref:XSTO:ABB');
  const item=links.relationships.find(e=>e.to==='abb'&&e.from==='investor');
  const holder=connections(abb,companies,{},graph({...links,relationships:[item]}))[0];
  const forged={...holder,capacity:'Reported beneficial owner',capacityLocator:'invented'};
  const [clean]=holderRows([forged]);
  assert.equal(clean.capacity,undefined);
  assert.equal(clean.capacityLocator,undefined);
  for(const patch of [{id:{}},{entity:'../abc'},{type:'financing'},{evidenceStatus:'unverified'},
    {publicationStatus:'private'},{requiresReview:true},{metadata:{approved:false}},{evidence:{held:true}}]){
    assert.deepEqual(holderRows([{...holder,...patch}]),[]);
  }
  const cited={...item,holderRole:'nominee',holderRoleLocator:'Note 2'};
  const receipt=connections(abb,companies,{},graph({...links,relationships:[cited]}))[0];
  assert.match(holderRows([receipt])[0].capacity,/Nominee/);
  receipt.url='https://example.test/replacement';
  assert.equal(holderRows([receipt])[0].capacity,undefined);
});
test('owner records with duplicate IDs, misdirected symbols or hidden nested sources are unavailable',()=>{
  for(const change of ['owner','position','target','receipt','private','duplicate','targetId','targetTicker','roleSource','wrongParty']){
    const doc=structuredClone(owners),o=doc.owners[0],item=o.investments[0];
    const x=item.ownership[0];
    if(change==='owner')doc.owners.push({...o,private:true});
    if(change==='position')item.bookValue.approved=false;
    if(change==='target')item.profitContribution[0].requiresReview=true;
    if(change==='receipt')x.rights={approved:false};
    if(change==='private')doc.reviewOnly=true;
    if(change==='duplicate')o.investments.push({...item,targetId:'different'});
    if(change==='targetId')item.targetId='other';
    if(change==='targetTicker')item.targetTicker='REACH.OL';
    if(change==='roleSource')x.holderRoleSourceUrl='https://example.test';
    if(change==='wrongParty')o.listingTickers=['NVDA'];
    const idx=maps.connectionIndex(companies,{owners:doc},null);
    assert.deepEqual(holderRows(idx.get('WAWI.OL')),[],change);
    assert.ok(!holderRows(idx.get('REACH.OL')).some(r=>r.percent===37.04));
    assert.equal(maps.ownershipSourcesReady({owners:doc,links},graph(links),companies),false,change);
  }
});

test('ownership coverage and both ends of a holding agree on directory conflicts',()=>{
  const ready=(doc,dir)=>maps.ownershipSourcesReady({owners:doc,links},graph(links),dir);
  assert.equal(ready(owners,companies),true);
  assert.equal(ready(owners),false);
  for(const kind of ['split','ownerCollision','targetCollision','wrongTarget','wrongOwner']){
    const doc=structuredClone(owners),o=doc.owners[0],directory=[...companies];
    const item=o.investments.find(x=>x.targetTicker==='WAWI.OL');
    if(kind==='split')o.listingTickers=['WWI.OL','NVDA'];
    if(kind==='wrongOwner')o.listingTickers=['NVDA'];
    if(kind==='wrongTarget')item.targetTicker='NVDA';
    if(kind.endsWith('Collision'))directory.push({id:'collision',name:'Shadow',
      listingIds:[kind==='ownerCollision'?'WWI.OL':'WAWI.OL']});
    const idx=maps.connectionIndex(directory,{owners:doc},null);
    assert.equal(ready(doc,directory),false,kind);
    for(const id of ['WWI.OL','WAWI.OL','NVDA','collision']){
      assert.ok(!(idx.get(id)||[]).some(e=>e.type==='reported ownership'&&e.title.startsWith('37.04%')),kind);
    }
    if(kind==='wrongTarget'||kind==='targetCollision'){
      assert.ok(holderRows(idx.get('REACH.OL')).some(h=>h.id==='WWI.OL'));
    }
  }
});

test('a missing profile preserves the cited disclosure without inventing a link',()=>{
  const directory=companies.filter(c=>c.id!=='WWI.OL');
  const index=maps.connectionIndex(directory,{owners},null);
  const stake=holderRows(index.get('WAWI.OL')).find(h=>h.percent===37.04);
  assert.ok(stake);
  assert.equal(stake.id,undefined);
  assert.equal(maps.ownershipSourcesReady({owners,links},graph(links),directory),false);
  const full=maps.connectionIndex(companies,{owners},null);
  assert.ok(full.get('WWI.OL').some(e=>e.other.includes('Hyundai Glovis')&&!e.id));
});

function renderMap(id,network,complete=true){
  const c=companies.find(x=>x.id===id);
  return maps.intelligence({...c,issuer:c},companies,{network,completeOwnership:complete,completeNetwork:complete},
    {links:network.get(id),ops:[],events:[]},[]).map;
}
const directSection=html=>html.split('id="cp-direct"')[1].split('id="cp-sources"')[0].split('class="cp-next"')[0];
const plain=html=>html.replace(/<[^>]+>/g,' ').replace(/\s+/g,' ');

test('both endpoints show the original direction, disclosure and conditions for opposing contracts',()=>{
  const network=maps.connectionIndex(companies,inputs,graph(links));
  for(const id of ['CRWV','NVDA']){
    const rows=directSection(renderMap(id,network)).split('</li>').map(plain);
    const capacity=rows.find(x=>x.includes('Conditional purchase'));
    assert.match(capacity,/CoreWeave.* → NVIDIA.*Service provider → named counterparty/);
    assert.match(capacity,/Disclosed 2025-09-15 · conditional commitment/);
    assert.match(capacity,/Form 8-K, Item 1.01.*not realized revenue/);
    assert.match(rows.find(x=>x.includes('NVIDIA GPU supply')),/NVIDIA.* → CoreWeave.*Reported supplier/);
  }
  for(const id of ['000660.KS','NVDA']){
    const html=directSection(renderMap(id,network));
    assert.match(plain(html),/SK hynix.* → NVIDIA.*Memory components/i);
    assert.ok(html.includes(network.get('000660.KS').find(e=>e.id==='NVDA').url));
    assert.match(html,/FY2026 Form 10-K, Item 1, Manufacturing/);
  }
});

test('only cited orders label customers and project awards preserve the actual counterparty',()=>{
  const network=maps.connectionIndex(companies,inputs,graph(links));
  const html=directSection(renderMap('AIR.PA',network));
  assert.match(plain(html),/Middle East Airlines.*customer at order date.*2019-06-17.*historical reported order.*Historical 2019 order/);
  assert.match(plain(html),/Life Flight Network.*customer at order date.*2026-10-26/);
  const doc=structuredClone(links);
  for(const e of doc.relationships.filter(e=>e.from==='airbus'))e.sourceUrl='https://example.org/unrelated';
  assert.doesNotMatch(directSection(renderMap('AIR.PA',maps.connectionIndex(companies,{links:doc},graph(doc)))),/customer/i);
  for(const change of [
    (node,e)=>node.name='Other party',(node,e)=>node.listingId='NVDA',
    (node,e)=>e.sourceLocator='Another note',(node,e)=>e.subject='Different order'
  ]){
    const altered=structuredClone(links);
    change(altered.entities.find(n=>n.id==='life-flight'),altered.relationships.find(e=>e.to==='life-flight'));
    const idx=maps.connectionIndex(companies,{links:altered},graph(altered));
    assert.equal(directSection(renderMap('AIR.PA',idx)).match(/customer at order date/g)?.length,1);
  }
  doc.relationships.find(e=>e.from==='nkt').id='unrelated-award';
  const unrelated=maps.connectionIndex(companies,{links:doc},graph(doc));
  assert.doesNotMatch(directSection(renderMap('NKT.CO',unrelated)),/Supplier → project developer/);
  const award=directSection(renderMap('NKT.CO',network));
  assert.match(award,/Supplier → project developer.*project supply award/s);
  assert.match(award,/legal purchasing entity and realized sales are not established/);
  assert.doesNotMatch(award,/customer/i);
  assert.match(plain(directSection(renderMap('unlisted:consto',network))),/Consto.* → Aibel AS.*Service provider/);
});

test('a second step retains its own counterparty, disclosure and limits without a parent contract',()=>{
  const network=maps.connectionIndex(companies,inputs,graph(links));
  const html=renderMap('034020.KS',network);
  assert.doesNotMatch(directSection(html),/CEZ.PR/);
  const indirect=html.split('class="cp-next"')[1].split('id="cp-sources"')[0];
  assert.match(plain(indirect),/do not establish a direct relationship.*Škoda Power.* → ČEZ.*Disclosed 2025-09-10 · award announced/);
  assert.match(indirect,/Joint press release, tender result and service scope.*no exact contract amount/s);
  assert.ok(indirect.includes(network.get('DSPW.PR').find(e=>e.id==='CEZ.PR').url));
});

test('each portfolio labels the reporting holder, retaining conflicts and unmatched evidence safely',()=>{
  for(const [role,label] of [['fund','Named investment fund'],['nominee','Nominee · underlying holder unknown'],
    ['custodian','Custodian · underlying holder unknown'],['beneficial_owner','Reported beneficial owner']]){
    const doc=structuredClone(links),item=doc.relationships.find(x=>x.from==='investor'&&x.to==='abb');
    Object.assign(item,{holderRole:role,holderRoleLocator:'Note <2>'});
    const index=()=>maps.connectionIndex(companies,{links:doc},graph(doc));
    const network=index();
    for(const id of ['INVE-B.ST','ref:XSTO:ABB']){
      const chart=renderMap(id,network).split('id="cp-ownership"')[1].split('id="cp-direct"')[0];
      assert.ok(chart.includes((id==='INVE-B.ST'?'Holder · Investor AB · ':'')+label+' · Note &lt;2&gt;'),id);
    }
    doc.relationships.push({...item,id:'conflicting-role',holderRole:role==='fund'?'custodian':'fund',holderRoleLocator:'Note 3'});
    const via=companies.find(c=>c.listingIds.includes('ref:XSTO:ERIC B')).id;
    const secondHop=idx=>renderMap(via,idx).split('class="cp-next"')[1].split('id="cp-sources"')[0];
    assert.ok(secondHop(network).includes(label+' · Note &lt;2&gt;'));
    const conflict=index();
    assert.doesNotMatch(secondHop(conflict),/Note &lt;2&gt;|Note 3/);
    for(const [id,out] of [['INVE-B.ST',true],['ref:XSTO:ABB',false]])
      assert.ok(!holderRows(conflict.get(id),out).some(r=>r.percent===14.6));
  }
  const portfolio=renderMap('WWI.OL',maps.connectionIndex(companies,inputs,graph(links))).split('class="cp-portfolio"')[1];
  assert.match(portfolio,/Hyundai Glovis.*Profile match unavailable.*role unspecified/s);
});

const message={id:'CDLR.OL:example',ticker:'CDLR.OL',type:'disclosure',sourceFeed:'newsweb',
  sourceIssuer:'CDLR',match:'issuer_code',identityTier:'issuer_verified',published:'2026-12-28T07:00:00Z',
  url:'https://newsweb.oslobors.no/message/689784',headline:'Installation contract with undisclosed client'};
// Synthetic pre-event compilation for the positive replay cases.
const priorLinks={...links,compiledOn:'2026-12-27',relationships:links.relationships.filter(
  e=>e.disclosedOn<='2026-12-27'&&e.reviewedOn<='2026-12-27')};
function replay({doc=priorLinks,g=graph(doc),directory=companies,feeds=[{items:[message]}]}={}){
  const c=directory.find(x=>x.id===message.ticker);
  const network=maps.connectionIndex(directory,{links:doc},g);
  const {map}=maps.intelligence({...c,issuer:c},directory,{network,replay:{directory,links:doc,graph:g,feeds}},
    {links:network.get(c.id),ops:[],events:[]},[]);
  return map.split('id="cp-replay"')[1]?.split('</section>')[0]||'';
}

test('replay keeps the client unknown and separates prior direct and indirect evidence',()=>{
  const html=replay({feeds:[{items:[message]},{items:[{...message}]}]});
  assert.equal(html.split(message.url).length,2);
  assert.match(plain(html),/2026-12-28.*07:00:00 UTC.*undisclosed client.*cannot identify/);
  assert.match(plain(html),/Cadeler → Ørsted.*Service provider.*2021-11-11.*signed at announcement.*Reviewed 2026-12-16.*pending/);
  assert.match(plain(html),/Indirect context.*Via Ørsted.*NKT.* → Ørsted.*project developer.*legal purchasing entity/);
  assert.doesNotMatch(html,/customer at order date/);
});

test('same-day, later, missing and unverified evidence cannot fill either hop',()=>{
  for(const compiledOn of ['2026-12-28','2026-12-30']){
    assert.match(replay({doc:{...priorLinks,compiledOn}}),/No earlier connections/);
  }
  for(const stamp of ['2026-12-15T21:59:00Z','2026-12-16T23:59:59Z']){
    assert.match(replay({feeds:[{items:[{...message,published:stamp}]}]}),/No earlier connections/);
  }
  for(const key of ['disclosedOn','reviewedOn']){
    for(const from of ['cadeler','nkt']){
      const doc=structuredClone(priorLinks);
      doc.relationships.find(x=>x.from===from)[key]='2026-12-28';
      const html=replay({doc});
      assert.doesNotMatch(html,/Hornsea/);
      if(from==='cadeler')assert.match(html,/No earlier connections/);
      else assert.match(html,/Cadeler announcement/);
    }
  }
  const doc=structuredClone(priorLinks);
  doc.compiledOn='2026-12-15';
  assert.match(replay({doc}),/No earlier connections/);
  const {nodes,edges}=graph(priorLinks);
  assert.match(replay({g:{nodes,edges}}),/No earlier connections/);
  assert.match(replay({doc:null,g:null}),/No earlier connections/);
  const raw=structuredClone(priorLinks),filtered=graph(raw);
  raw.relationships.push({...raw.relationships.find(x=>x.from==='cadeler'),private:true});
  assert.match(replay({doc:raw,g:filtered}),/No earlier connections/);
});

test('replay refuses ambiguous events and issuer aliases before ordinary news deduplication',()=>{
  for(const patch of [{published:'2026-12-28T07:01:00Z'},{sourceIssuer:'OTHER'},{ticker:'CADLR.OL'},
      {identityTier:'named_reference'},{private:true},{headline:'Conflicting text'},
      {url:'https://newsweb.oslobors.no/message/12345'}]){
    const bad={...message,...patch};
    for(const items of [[message,bad],[bad,message]])assert.equal(replay({feeds:[{items}]}),'');
  }
  for(const patch of [{published:'2026-02-31T02:00:00Z'},{published:'2026-12-28'},{published:'2999-12-28T07:00:00Z'},
    {routine:true},{dateType:'offer deadline'},{sourceFeed:'other'},{url:'https://example.org/message/689784'}])
    assert.equal(replay({feeds:[{items:[{...message,...patch}]}]}),'');
  assert.equal(replay({feeds:[{private:true,items:[message]}]}),'');
  assert.equal(replay({feeds:[]}), '');
  assert.equal(replay({directory:[...companies,{id:'shadow',listingIds:['CDLR.OL']}]}),'');
});

test('replay rejects withheld copies and contradictory issuer and archive metadata',()=>{
  for(const patch of [{status:'restricted'},{status:'held'},{evidenceStatus:'unverified'},
      {id:'OTHER.OL:example'},{name:'Another issuer'}]){
    const bad={...message,...patch};
    for(const items of [[bad],[bad,message],[message,bad]])assert.equal(replay({feeds:[{items}]}),'');
  }
  for(const patch of [{generated:'2026-12-28T06:59:59Z'},{month:'2026-11'},
      {status:'restricted'},{evidenceStatus:'pending'}]){
    const feed={items:[message],...patch};
    assert.equal(replay({feeds:[{items:[message]},feed]}),'');
  }
  assert.ok(replay({feeds:[{generated:'2026-12-28T07:00:00Z',items:[{...message,name:'Cadeler'}]}]}));
});

test('as-of graph keeps opposite directions and excludes claims without dated graph provenance',()=>{
  const idx=maps.connectionIndex(companies,{...inputs,links:priorLinks},graph(priorLinks),'2026-12-28');
  const pair=idx.get('CRWV').filter(e=>e.id==='NVDA');
  assert.ok(pair.some(e=>e.outgoing&&e.status==='conditional commitment'));
  assert.ok(pair.some(e=>!e.outgoing&&e.kind==='supplies'));
  assert.ok(!idx.get('WAWI.OL').some(e=>e.type==='reported ownership'));
  assert.ok(![...idx.values()].flat().some(e=>e.review));
  const stake=holderRows(idx.get('ref:XSTO:ABB')).find(r=>r.id==='INVE-B.ST');
  assert.equal(stake.asOf,'2026-09-30');
  assert.equal(holderRows(maps.connectionIndex(companies,inputs,graph(links),'2026-10-01').get('ref:XSTO:ABB')).length,0);
});

test('WWI and WAWI retain one latest stake and a separate same-report comparison',()=>{
  const network=maps.connectionIndex(companies,inputs,graph(links));
  for(const [id,out] of [['WWI.OL',true],['WAWI.OL',false]]){
    const visible=holderRows(network.get(id),out).filter(r=>r.id===(out?'WAWI.OL':'WWI.OL'));
    assert.deepEqual(visible.map(r=>[r.percent,r.asOf,r.at]),[[37.04,'2026-10','2026-11-04']]);
    const page=renderMap(id,network);
    assert.equal(page.split('class="cp-position-history"').length,2);
    const history=page.split('class="cp-position-history"')[1].split('</details>')[0];
    assert.match(plain(history),/37\.9%.*2026-09-30.*Note 4, p\. 22.*37\.04%.*2026-10.*Note 17, p\. 28.*basis is unspecified/);
    assert.doesNotMatch(history,/2026-10-01|voting rights|share capital|percentage points/);
    assert.equal(history.split('Disclosed 2026-11-04').length,3);
    assert.equal(history.split('wilhelmsen-q3-2026-report.pdf').length,3);
    assert.doesNotMatch(directSection(page),/37\.9%|cp-position-history/);
  }
  const replay=maps.connectionIndex(companies,inputs,graph(links),'2026-12-28');
  assert.doesNotMatch(renderMap('WAWI.OL',replay),/cp-position-history/);
});

test('comparison requires both reviewed receipts, exact parties and nonoverlapping dates',()=>{
  for(const patch of [{asOf:'2026-10-01'},{sourceLocator:''}, {asOf:'2026-10',precision:'month'},
    {sourceUrl:'https://www.wilhelmsen.com/other.pdf'}, {private:true}, {basis:'voting_rights'},
    {holderRole:'fund',holderRoleLocator:'Note 4'}, {publishedOn:'2026-11-05'}]){
    const doc=structuredClone(owners);
    const item=doc.owners[0].investments.find(x=>x.targetTicker==='WAWI.OL');
    Object.assign(item.ownership.find(x=>x.asOf==='2026-09-30'),patch);
    const network=maps.connectionIndex(companies,{links,owners:doc},graph(links));
    for(const id of ['WWI.OL','WAWI.OL'])assert.doesNotMatch(renderMap(id,network),/cp-position-history/);
  }
  const dir=companies.filter(c=>c.id!=='WWI.OL');
  assert.doesNotMatch(renderMap('WAWI.OL',maps.connectionIndex(dir,inputs,graph(links))),/cp-position-history/);
  const network=maps.connectionIndex(companies,inputs,graph(links));
  const rows=network.get('WAWI.OL');
  network.set('WAWI.OL',rows.map(r=>({...r})));
  assert.doesNotMatch(renderMap('WAWI.OL',network),/cp-position-history/);
});

test('future publication and compilation or repeated receipts do not establish ownership changes',()=>{
  for(const future of [true,false]){
    const doc=structuredClone(owners);
    const item=doc.owners[0].investments.find(x=>x.targetTicker==='WAWI.OL');
    if(future){
      doc.compiledOn='2999-12-31';
      for(const x of item.ownership)x.publishedOn='2999-12-30';
    }else item.ownership.push({...item.ownership[0]});
    const network=maps.connectionIndex(companies,{links,owners:doc},graph(links));
    assert.doesNotMatch(renderMap('WAWI.OL',network),/cp-position-history/);
  }
});

test('only two verified, matched share-capital receipts can produce a change on both profiles',()=>{
  const make=(patch={},extra=false)=>{
    const doc=structuredClone(links);
    const current=doc.relationships.find(e=>e.from==='investor'&&e.to==='abb');
    Object.assign(current,{holderRole:'fund',holderRoleLocator:'Named fund, p. 4'});
    const earlier={...current,id:'earlier-abb',ownershipPercent:13.1,eventOn:'2026-06-30',
      subject:'13.1% of share capital on 2026-06-30',disclosedOn:'2026-07-10',
      sourceLocator:'Capital table, p. 3',holderRoleLocator:'Named fund, p. 3',
      sourceUrl:'https://example.org/earlier',...patch};
    doc.relationships.unshift(earlier);
    if(extra==='duplicate')doc.relationships.push({...earlier,id:'copied-abb'});
    if(extra==='compiled'||extra==='future')doc.compiledOn='2999-12-31';
    if(extra==='future')earlier.reviewedOn=current.reviewedOn='2999-12-30';
    if(extra===true)doc.relationships.push({...earlier,id:'conflicting-abb',ownershipPercent:14,
      subject:'14% of share capital on 2026-06-30'});
    return maps.connectionIndex(companies,{links:doc},graph(doc));
  };
  const good=make();
  for(const id of ['INVE-B.ST','ref:XSTO:ABB']){
    const section=renderMap(id,good).split('class="cp-position-history"')[1].split('</details>')[0];
    assert.match(plain(section),/13\.1%.*2026-06-30.*2026-07-10.*Named fund, p\. 3.*14\.6%.*2026-09-30.*Named fund, p\. 4.*\+1\.5 percentage points/);
    assert.ok(section.includes('https://example.org/earlier'));
    assert.match(section,/does not establish a purchase or sale/);
  }
  for(const patch of [{holderRole:'nominee'},{holderRoleLocator:''},{ownershipBasis:'voting_rights'},
    {eventOn:'2026-09-30',subject:'13.1% of share capital on 2026-09-30',disclosedOn:'2026-10-16'},
    {disclosedOn:'2999-12-31'},{id:'investor-to-abb-2026-10-16'},{private:true},
    {from:'equinor'},{to:'orsted'},{disclosedOn:'2026-11-01'}]){
    assert.doesNotMatch(renderMap('INVE-B.ST',make(patch)),/cp-position-history/);
  }
  for(const extra of [true,'duplicate','future','compiled']){
    assert.doesNotMatch(renderMap('INVE-B.ST',make({},extra)),/cp-position-history/);
  }
  assert.doesNotMatch(renderMap('INVE-B.ST',maps.connectionIndex(companies,{links},
    {nodes:graph(links).nodes,edges:graph(links).edges})),/cp-position-history/);
});

test('graph, loader and renderer use one explicit cache version',()=>{
  const asset=p=>readFileSync(new URL('../'+p,import.meta.url),'utf8');
  const html=asset('company-preview.html'),loader=asset('sw2/company-v2.js');
  function shared(page,js){
    const tags=page.match(/<script\b[^>]*\bsrc="(?:company-network-v84|sw2\/company-v2)\.js[^"]*"[^>]*>/g)||[];
    const graph=tags[0]?.match(/src="company-network-v84\.js\?v=(data\d+)"/)?.[1];
    const entry=tags[1]?.match(/src="sw2\/company-v2\.js\?v=(data\d+)"/)?.[1];
    const renderer=js.match(/from "\.\/company-intelligence\.js\?v=(data\d+)"/)?.[1];
    return tags.length===2 && !!graph && graph===entry && graph===renderer;
  }
  assert.ok(shared(html,loader));
  assert.equal(shared(html.replace(/company-network-v84\.js\?v=data\d+/,'company-network-v84.js'),loader),false);
  assert.equal(shared(html.replace(/company-v2\.js\?v=data\d+/,'company-v2.js?v=data000'),loader),false);
  assert.equal(shared(html,loader.replace(/company-intelligence\.js\?v=data\d+/,'company-intelligence.js?v=data000')),false);
});

test('old graphs cannot claim full coverage',()=>{
  const {nodes,edges}=graph(links),stale={nodes,edges};
  assert.equal(maps.ownershipSourcesReady(inputs,stale,companies),false);
  const network=maps.connectionIndex(companies,inputs,stale);
  assert.match(renderMap('NVDA',network,false),/Some relationship sources are unavailable/);
  assert.equal(network.get('000660.KS').some(e=>e.id==='NVDA'),false);
  assert.ok(holderRows(network.get('WAWI.OL')).some(e=>e.id==='WWI.OL'));
});

test('a named mention is not a verified directory identity even with matching listing keys',()=>{
  const abb=companies.find(c=>c.id==='ref:XSTO:ABB');
  const mention={...abb,identityTier:'named_reference'};
  const directory=companies.map(c=>c===abb?mention:c);
  const resolver=maps.issuerResolver(directory);
  assert.equal(resolver.lookup(abb.id),undefined);
  assert.equal(resolver.resolve(links.entities.find(n=>n.id==='abb')),undefined);
  const index=maps.connectionIndex(directory,inputs,graph(links));
  assert.deepEqual(index.get(abb.id),[]);
  assert.ok(!index.get('INVE-B.ST').some(edge=>edge.id===abb.id));
});

test('Registry generation 78 links preserve each source in both directions and reject conflicting identities',()=>{
  const keys={
    'unlisted:resonac':'entity:JP:3011101018084','unlisted:taqa-bratani':'entity:GB:05975475',
    'unlisted:vard':'entity:NO:980100820','unlisted:nct-offshore-a-s':'entity:DK:37474592',
    'unlisted:deca-cables':'entity:CA:1311372','unlisted:decathlon':'entity:FR:306138900',
    'unlisted:cooperatieve-rabobank-u-a':'entity:NL:30046259','V6C.DE':'listing:XETR:V6C'
  };
  // Supply only absent profiles on the pre-sync release branch. Use real directory rows after sync.
  const rows=[...companies];
  for(const [id,member] of Object.entries(keys)){
    const listed=id==='V6C.DE';
    if(!rows.some(c=>c.id===id))rows.push({id,members:[member],listingIds:listed?[id]:[],
      isin:listed?'DE0007846867':null,kind:listed?'listed':'unlisted'});
    assert.deepEqual(rows.find(c=>c.id===id).members,[member]);
  }
  const g=graph(links),index=cs=>maps.connectionIndex(cs,{links},g),net=index(rows);
  const pairs=[
    ['unlisted:resonac','IFX.DE','2026-12-21'],['MYCR.ST','V6C.DE','2026-12-22'],
    ['DOFG.OL','unlisted:taqa-bratani','2026-12-21'],['FCT.MI','unlisted:vard','2026-12-22'],
    ['unlisted:vard','unlisted:nct-offshore-a-s','2026-12-22'],['PRY.MI','unlisted:deca-cables','2026-11-30'],
    ['unlisted:exotec','unlisted:decathlon','2026-03-24'],
    ['registry:XOSL:BBG006FCV2Q6','ref:XOSL:EQNR','2026-12-28'],
    ...['ref:XCSE:DANSKE','ref:XOSL:DNB','ref:XHEL:NDA FI','unlisted:cooperatieve-rabobank-u-a']
      .map(id=>[id,'AFISH.OL','2026-12-28'])
  ];
  for(const [from,to,date] of pairs){
    const hits=(idx,id,other)=>idx.get(id).filter(e=>e.id===other&&e.at===date);
    const a=hits(net,from,to),b=hits(net,to,from);
    assert.deepEqual([a.length,b.length],[1,1],from+' to '+to);
    assert.equal(a[0].outgoing,true);
    assert.equal(b[0].outgoing,false);
    assert.ok(a[0].locator&&a[0].url.startsWith('https://'));
    assert.equal(a[0].url,b[0].url);
    assert.equal(a[0].locator,b[0].locator);
    for(const id of [from,to].filter(id=>keys[id])){
      const conflict=index([...rows,{id:'shadow',members:[keys[id]],listingIds:[]}]);
      assert.equal(hits(conflict,from,to).length+hits(conflict,to,from).length,0);
    }
  }
  const wrong=index(rows.map(c=>c.id==='V6C.DE'?{...c,isin:'DE0000000000'}:c));
  assert.ok(!wrong.get('MYCR.ST').some(e=>e.id==='V6C.DE'));
});
