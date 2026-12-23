import test from 'node:test';
import assert from 'node:assert/strict';
import {screen,verifyQueue,reviewDirectory} from '../scripts/onboarding_verifier.mjs';
import {verifyRegistry} from '../scripts/verify_onboarding_registry.mjs';
import {generateKeyPairSync,sign} from 'node:crypto';
import {canonicalBytes,digest} from '../worker/onboarding/identity.js';

const asOf='2026-12-15T18:00:00Z', now=Date.parse(asOf), base='100000000000000005';
const lei=base+String(98n-BigInt(base+'00')%97n).padStart(2,'0');
const isin='NO0012345679', origin='https://authority.example';
function fixture(listed) {
  const item={key:'fixture',name:'Fjordlys Kraft ASA',tickerMentioned:listed,
    resolution:{lei,checkedAt:asOf,legalName:'Fjordlys Kraft ASA',country:'NO',registrationNumber:'111333222',
      registrationStatus:'ISSUED',sourceUrl:'https://search.gleif.org/#/record/'+lei,
      status:listed?'listed':'needs_human',isin:listed?isin:undefined}};
  const row={lei,country:'NO',registrationNumber:'111333222',active:true,sourceUrl:origin+'/issuer',
    sector:'Energy',asOf,...(listed?{isin,mic:'XOSL',symbol:'FJKR',securityType:'equity',listingStatus:'listed'}:
      {listingStatus:'unlisted'})};
  const source={authority:listed?'exchange':'registry',mic:'XOSL',country:'NO',origin,publicReferenceAllowed:true,records:[row]};
  return {item,row,source};
}

for (const listed of [true,false]) {
  test('review requires independent current evidence for '+(listed?'listed':'unlisted'),async()=>{
    const {item,row,source}=fixture(listed);
    const run=async(sources=[source],dir=[],items=[item])=>(await screen(items,dir,sources,now))[0].status;
    assert.equal(await run(),listed?'listed':'unlisted');
    assert.equal(await run([]),'needs_human');
    assert.equal(await run([source,fixture(!listed).source]),'needs_human');
    assert.equal(await run([source],[{name:item.name}]),'needs_human');
    assert.equal(await run([source],[],[item,item]),'needs_human');
    assert.equal(await run([{...source,publicReferenceAllowed:false}]),'needs_human');
    for(const change of [{listingStatus:null},{active:false},{asOf:'2026-11-30T00:00:00Z'},
                         {registrationNumber:'0000'},{sourceUrl:'https://elsewhere.example'}])
      assert.equal(await run([{...source,records:[{...row,...change}]}]),'needs_human');
    if (!listed) {
      item.tickerMentioned=true;
      assert.equal(await run(),'needs_human');
      item.tickerMentioned=false;
    }
    item.resolution.registrationStatus='LAPSED';
    assert.equal(await run(),'needs_human');
  });
}
test('unsigned and modified registries cannot replace the review queue',async()=>{
  await assert.rejects(verifyQueue({snapshot:{},window:{schema:1,items:[]}}));
  const {publicKey,privateKey}=generateKeyPairSync('ed25519');
  const jwk=publicKey.export({format:'jwk'}),kid=(await digest(jwk)).slice(0,16);
  const pin={alg:'Ed25519',kid,jwk};
  const prior={generation:44,baseline:{count:521,digest:'e'.repeat(64)},added:[]};
  const payload={...prior,schema:'stockwatch-company-registry/v1',registryDigest:'1'.repeat(64)};
  const snapshot={payload,signature:{alg:'Ed25519',kid,value:sign(null,canonicalBytes(payload),privateKey).toString('base64url')}};
  assert.equal((await verifyRegistry(snapshot,pin,prior)).generation,44);
  await assert.rejects(verifyRegistry(snapshot,pin,{...prior,generation:45}));
  payload.generation++;
  await assert.rejects(verifyRegistry(snapshot,pin,prior));
});

test('a signed revision cannot appear at an old generation, change, or vanish',async()=>{
  const {generateKeyPairSync,sign}=await import('node:crypto');
  const {canonicalBytes,digest}=await import('../worker/onboarding/identity.js');
  const {verifyRegistry}=await import('../scripts/verify_onboarding_registry.mjs');
  const {privateKey,publicKey}=generateKeyPairSync('ed25519');
  const jwk=publicKey.export({format:'jwk'}),kid=(await digest(jwk)).slice(0,16),pin={alg:'Ed25519',kid,jwk};
  const prior={generation:44,baseline:{count:521,digest:'e'.repeat(64)},added:[]};
  const payload={...prior,schema:'stockwatch-company-registry/v1',registryDigest:'1'.repeat(64)};
  const verify=prev=>verifyRegistry({payload,signature:{alg:'Ed25519',kid,value:sign(null,canonicalBytes(payload),privateKey).toString('base64url')}},pin,prev);
  payload.listingRevision={id:'EIOF-ELLOS-1',generation:44,rows:[]};
  await assert.rejects(verify(prior));
  payload.generation=45;
  await assert.rejects(verify(prior));
  const saved=structuredClone(payload);
  delete payload.listingRevision;
  payload.generation=46;
  await assert.rejects(verify(saved));
});

test('official directory sources have fixed hosts, licenses, date and listing scope',async()=>{
 const {officialSources}=await import('../scripts/onboarding_verifier.mjs');
 const {item,row}=fixture(true);
 const r=item.resolution;
 Object.assign(r,{country:'US',isin:'US0378331005'});
 Object.assign(row,{asOf,legalName:r.legalName,country:'US',mic:'XNAS',cik:'0000000123',sic:'7370',
   isin:r.isin,sourceUrl:'https://data.sec.gov/submissions/CIK0000000123.json',evidence:['https://www.sec.gov/files/company_tickers_exchange.json']});
 const feed={origin:'https://data.sec.gov',license:'https://www.sec.gov/about/webmaster-frequently-asked-questions',
   mic:'XNAS',publicReferenceAllowed:true,authority:'regulator',records:[row]};
 const run=async f=>(await screen([item],[],officialSources({schema:1,generated:asOf,sources:[f]},now),now))[0].status;
 assert.equal(await run(feed),'listed');
 assert.deepEqual(officialSources({schema:1,generated:asOf,sources:[feed,{...feed,publicReferenceAllowed:false}]},now),[]);
 for(const change of [{origin:'https://example.org'},{publicReferenceAllowed:false},{license:'unknown'},{authority:'exchange'},
   {records:[{...row,sourceUrl:'https://data.sec.gov/other'}]},{records:[{...row,registrationNumber:'00000000'}]},
   {records:[{...row,cik:'222'}]},{records:[{...row,legalName:'Wrong'}]}])assert.equal(await run({...feed,...change}),'needs_human');
 assert.deepEqual(officialSources({schema:1,generated:asOf,sources:[feed]},now+4*86400000),[]);
});

test('Japan requires explicit EDINET status with an exact issuer key and credit',async()=>{
 const {officialSources}=await import('../scripts/onboarding_verifier.mjs');
 const {item,row}=fixture(false);
 Object.assign(item.resolution,{country:'JP',registrationNumber:'1234567890123'});
 Object.assign(row,{country:'JP',registrationNumber:'1234567890123',edinet:'E00001',legalName:item.name,
   sourceDate:asOf.slice(0,10),sourceUrl:'https://disclosure2dl.edinet-fsa.go.jp/searchdocument/codelist/Edinetcode.zip'});
 const feed={authority:'registry',country:'JP',origin:'https://disclosure2dl.edinet-fsa.go.jp',publicReferenceAllowed:true,
   license:'https://www.digital.go.jp/en/resources/open_data/public_data_license_v1.0',
   credit:'Nordl adaptation of FSA Japan EDINET code list, PDL 1.0',records:[row]};
 const run=async f=>(await screen([item],[],officialSources({schema:1,generated:asOf,sources:[f]},now),now))[0].status;
 assert.equal(await run(feed),'unlisted');
 Object.assign(item.resolution,{nativeLegalName:'株式会社試験',registeredAs:'0100-01-000001',
   registrationAuthority:'RA000412',registrationNumber:'6010001000001'});
 row.registrationNumber=item.resolution.registrationNumber;
 assert.equal(await run(feed),'needs_human');
 row.registeredAs=item.resolution.registeredAs;
 assert.equal(await run(feed),'unlisted');
 item.resolution.registeredAs='0100-01-000002';
 assert.equal(await run(feed),'needs_human');
 item.resolution.registeredAs=row.registeredAs;
 for(const change of [{credit:null},{records:[{...row,listingStatus:''}]},{records:[{...row,symbol:'JP'}]},
   {records:[{...row,sourceDate:'2025-01-01'}]}])assert.equal(await run({...feed,...change}),'needs_human');
});

test('review compares the full matching directory and signed pending additions',async()=>{
  const {item,source}=fixture(true);
  const verified={generation:5,payloadHash:'hash'};
  const coverage={generation:5,total:1,listed:0,unlisted:1};
  const rows=[{id:'one',kind:'unlisted',name:'First',aliases:['Fjordlys Kraft']}];
  const doc={schema:1,...verified,coverage,companies:rows};
  const all=reviewDirectory(doc,verified,coverage,[{name:'Second'}]);
  assert.equal(all.length,2);
  assert.equal((await screen([item],all,[source],now))[0].reason,'Possible existing company');
  for(const changed of [{generation:4},{payloadHash:'old'},{companies:[]},
                        {companies:[{...rows[0],kind:'listed'}]}])
    assert.throws(()=>reviewDirectory({...doc,...changed},verified,coverage,[]));
});

test('registration formats are country-specific and still need exact independent proof',async()=>{
  for (const [country,number] of [['DE','HRB 126492'],['AT','76023z']]) {
    const {item,row,source}=fixture(true);
    Object.assign(item.resolution,{country,registrationNumber:number});
    Object.assign(row,{country,registrationNumber:number});
    const result=async()=> (await screen([item],[],[source],now))[0].status;
    assert.equal(await result(),'listed');
    row.registrationNumber=number+'1';
    assert.equal(await result(),'needs_human');
    row.registrationNumber=number;
    row.country=item.resolution.country='NO';
    assert.equal(await result(),'needs_human');
  }
});

test('BSP cannot be proposed twice even when the name or listing changes',async()=>{
  const {item}=fixture(true);
  Object.assign(item.resolution,{legalName:'BENDING SPOONS S.P.A.',country:'IT',isin:'IT0005717696',
    registrationNumber:'08931860962',lei:'8156003EE5CFCCBBEB31'});
  item.name='Bending Spoons S.p.A.';
  for(const existing of [{name:'Bending Spoons S.p.A.'},{name:'Earlier name',isin:item.resolution.isin},
                         {name:'Other',lei:item.resolution.lei}])
    assert.equal((await screen([item],[existing],[],now))[0].reason,'Possible existing company');
});

test('both admission paths bind the exact current match and hold aliases and ambiguity',async()=>{
 for(const listed of [true,false]){
  const {item,row,source}=fixture(listed);
  const run=async(items=[item],directory=[])=>(await screen(items,directory,[source],now))[0];
  const first=await run();
  assert.match(first.verification.matchHash,/^[a-f0-9]{64}$/);
  assert.equal(first.verification.asOf,asOf);
  row.asOf='2026-12-15T17:59:00Z';
  assert.equal((await run()).verification.matchHash,first.verification.matchHash);
  row.sourceUrl=origin+'/different';
  assert.notEqual((await run()).verification.matchHash,first.verification.matchHash);
  if(listed)assert.equal((await run([item],[{mic:'XOSL',symbol:'fjkr'}])).status,'needs_human');
  const held=await run([item,{key:'other',name:'Fjordlys Kraft AS',resolution:{status:'pending'}}]);
  assert.equal(held.status,'needs_human');
  assert.equal(held.verification,undefined);
  item.name='Fjordlys Kraft Holdings ASA';
  assert.equal((await run()).status,'needs_human');
  item.name=item.resolution.legalName;
  item.resolution.ambiguousSecurities=true;
  assert.equal((await run()).status,'needs_human');
 }
});

test('both kinds at 26 and 50 and no partial verification on oversize input',async()=>{
 for(const listed of [true,false]){
  for(const n of [26,50]){
   const {item,source}=fixture(listed);
   const items=Array.from({length:n-1},(_,i)=>({key:String(i),name:'Pending '+i,resolution:{status:'pending'}}));
   items.push(item);
   assert.equal((await screen(items,[],[source],now)).at(-1).status,listed?'listed':'unlisted');
   if(n===50)await assert.rejects(screen([...items,items[0]],[],[source],now),/window/);
  }
 }
});

test('international formatting can hold a duplicate but cannot authorize a join',async()=>{
 for(const country of ['NO','AU']){
  const {item,row,source}=fixture(true);
  for(const o of [item.resolution,row])Object.assign(o,{country,registrationNumber:'123 456 789'});
  const run=async(directory=[])=>(await screen([item],directory,[source],now))[0].status;
  assert.equal(await run(),'listed');
  assert.equal(await run([{name:'Other Name',country,registrationNumber:'123456789'}]),'needs_human');
  row.registrationNumber='123456789';
  assert.equal(await run(),'needs_human');
 }
});

test('Canadian federal issuer requires recent SEC foreign filing plus domestic ISIN and US exchange',async()=>{
 const {officialSources}=await import('../scripts/onboarding_verifier.mjs');
 const {item,row}=fixture(true);
 const identity={country:'CA',registrationNumber:'123456-7',isin:'CA7800871021'};
 Object.assign(item.resolution,identity);
 Object.assign(row,identity,{legalName:item.name,mic:'XNYS',cik:'0000000123',sic:'7370',
   incorporation:'Z4',foreignForm:'40-F',foreignDate:'2026-12-10',
   sourceUrl:'https://data.sec.gov/submissions/CIK0000000123.json',evidence:['https://www.sec.gov/files/company_tickers_exchange.json']});
 const feed={origin:'https://data.sec.gov',license:'https://www.sec.gov/about/webmaster-frequently-asked-questions',
   mic:'XNYS',publicReferenceAllowed:true,authority:'regulator',records:[row]};
 const run=async change=>(await screen([item],[],officialSources({schema:1,generated:asOf,
   sources:[{...feed,records:[{...row,...change}]}]},now),now))[0].status;
 assert.equal(await run({}),'listed');
 for(const change of [{incorporation:'CA'},{isin:'US0378331005'},{foreignDate:'2026-12-16'},
   {foreignDate:'2026-02-01'},{foreignDate:'2026-11-31'},{foreignForm:'10-Q'},{registrationNumber:'1234567'},
   {symbol:'A.B'},{securityType:'ADR'},{evidence:[]}])assert.equal(await run(change),'needs_human');
});
