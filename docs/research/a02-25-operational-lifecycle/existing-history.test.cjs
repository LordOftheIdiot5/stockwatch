'use strict';
// Native offline contract test of the existing importer, not a provider or scheduler.
const assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path'),crypto=require('node:crypto'),{spawnSync}=require('node:child_process');
const {blob,sha,digest}=require('../a02-22-real-economy/retained-runner.cjs');
const {signed}=require('../a02-24-admission-lifecycle/lifecycle.cjs'),{planWork}=require('./scoped-work.cjs');
const importer=path.resolve(__dirname,'../../../scripts/import_licensed_history.py');
assert.equal(blob(fs.readFileSync(importer)),'22cc054c0cd3813269bce69a98141fb3c3bd0a49');
const root=fs.mkdtempSync(path.join(os.tmpdir(),'a0225-history-')),k=crypto.generateKeyPairSync('ed25519'),sign=x=>signed(x,k.privateKey),ticker='A0225-SCRATCH',asOf='2026-12-11';
const group={scope:'listing',subject:'listing:ZZZZ:'+ticker,capability:'historical_prices',status:'await_entitlement'};group.id=digest([group.scope,group.subject,group.capability]);
const adapterId='licensed_history_existing',sourceId='synthetic_fixture',adapters={[adapterId]:{capability:group.capability,scope:group.scope,sourceId,phases:['backfill','refresh'],site:'stockwatch',authorized:true}};
const manifest={assetType:'equity',ticker,provider:'Synthetic fixture only',licenseReference:'https://example.invalid/license',sourceUrl:'https://example.invalid/history',redistributionPermitted:true,derivedResearchPermitted:false,currency:'USD',adjusted:false};
const one='date,close,volume\n2026-12-01,10,100\n2026-12-02,11,101\n2026-12-03,12,102\n',two='date,close,volume\n2026-12-02,11,101\n2026-12-03,12,102\n2026-12-04,13,103\n';let n=0;const test=(label,f)=>{f();n++;console.log('PASS '+label)};
const receipts=[];
function execute(csv,m,phase,from,through){
 const evidenceDigest=digest([sha(Buffer.from(csv)),sha(Buffer.from(JSON.stringify(m)))]),grant=sign({scope:'scratch_collector_plan',groupId:group.id,capability:group.capability,subject:group.subject,adapterId,sourceId,phase,from,through,validUntil:asOf,collectionAllowed:true,retentionAllowed:true,evidenceDigest});
 const plan=planWork({work:group,grant,grantKey:k.publicKey,adapters,asOf,phase,from,through,previousReceipts:receipts,receiptKey:k.publicKey});if(plan.status==='already_completed')return plan.status;
 assert.equal(m.ticker,ticker);assert.equal(grant.body.evidenceDigest,evidenceDigest);for(const row of csv.trim().split('\n').slice(1)){const d=row.split(',')[0];assert.ok(d>=from&&d<=through)}
 const csvPath=path.join(root,'input.csv'),manifestPath=path.join(root,'manifest.json');fs.writeFileSync(csvPath,csv);fs.writeFileSync(manifestPath,JSON.stringify(m));
 const result=spawnSync('python3',['-c','import importlib.util,sys; from pathlib import Path; s=importlib.util.spec_from_file_location("existing",sys.argv[1]); m=importlib.util.module_from_spec(s);s.loader.exec_module(m);print(m.import_csv(Path(sys.argv[2]),sys.argv[3],sys.argv[4]))',importer,root,csvPath,manifestPath],{encoding:'utf8',timeout:10000,maxBuffer:65536});
 if(result.status!==0)throw Error(result.stderr||'import failed');const raw=fs.readFileSync(path.join(root,'data/history',ticker+'.json'));const payload=JSON.parse(raw);assert.equal(payload.ticker,ticker);assert.equal(payload.source,m.provider);
 receipts.push(sign({scope:'scratch_collector_receipt',workId:plan.id,resultDigest:sha(raw),readbackVerified:true,status:'completed'}));return payload;
}
try{fs.writeFileSync(path.join(root,'watchlist.json'),JSON.stringify({tickers:[{ticker}]}));
 test('existing licensed importer performs initial scratch backfill',()=>assert.equal(execute(one,manifest,'backfill','2026-12-01','2026-12-03').bars.length,3));
 test('existing importer extends history on subsequent refresh',()=>assert.equal(execute(two,manifest,'refresh','2026-12-02','2026-12-04').bars.length,4));
 test('signed receipt prevents duplicate importer call',()=>assert.equal(execute(two,manifest,'refresh','2026-12-02','2026-12-04'),'already_completed'));
 test('existing importer rejects conflicting correction',()=>assert.throws(()=>execute(two.replace('13,103','99,103'),manifest,'refresh','2026-12-01','2026-12-04'),/Conflicting historical observation/));
 test('existing importer rejects insufficient redistribution grant',()=>assert.throws(()=>execute(two,{...manifest,redistributionPermitted:false},'refresh','2026-12-02','2026-12-05'),/explicitly authorize public redistribution/));
 test('failed imports preserve accepted four dated observations',()=>{const bars=JSON.parse(fs.readFileSync(path.join(root,'data/history',ticker+'.json'))).bars;assert.equal(bars.length,4);assert.equal(bars.at(-1).close,13);assert.equal(receipts.length,2)});
 console.log(JSON.stringify({node:process.version,checks:n,scope:'existing exact Python importer; synthetic licensed CSV and manifest; scratch only; no live collector or provider permission'}));
}finally{fs.rmSync(root,{recursive:true,force:true})}
