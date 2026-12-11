'use strict';
// Exact existing licensed importer. Scratch-only, no provider calls.
const fs=require('node:fs'),path=require('node:path'),{spawnSync}=require('node:child_process');
const {blob,sha,digest}=require('../a02-22-real-economy/retained-runner.cjs');
const {planWork}=require('../a02-25-operational-lifecycle/scoped-work.cjs');
const importer=path.resolve(__dirname,'../../../scripts/import_licensed_history.py');
function prepare(state,input,cfg){
 if(cfg.mode!=='scratch_only'||!Buffer.isBuffer(input.csv)||!Buffer.isBuffer(input.manifest)||input.csv.length>1000000||input.manifest.length>16384)throw Error('history input bound');
 const work=state.work?.groups.find(x=>x.id===input.groupId),row=state.registry.listings.find(x=>x.id===work?.subject);
 if(!work||work.capability!=='historical_prices'||!row||state.registry.benchmarkIds.includes(row.id)||!/^SCRATCH[A-Z0-9_-]*$/.test(row.symbol))throw Error('scratch listing required');
 const p=planWork({work,grant:input.grant,grantKey:cfg.grantKey,adapters:cfg.adapters,asOf:input.asOf,phase:input.phase,from:input.from,through:input.through});
 const evidenceDigest=digest([sha(input.csv),sha(input.manifest)]),m=JSON.parse(input.manifest);
 if(input.grant.body.evidenceDigest!==evidenceDigest||input.grant.body.displayAllowed!==true||p.adapterId!=='licensed_history_existing'||m.assetType!=='equity'||m.ticker!==row.symbol||m.redistributionPermitted!==true)throw Error('history source scope');
 const lines=input.csv.toString('utf8').trim().split(/\r?\n/);if(lines[0]!=='date,close,volume'||lines.length<4||lines.some((x,i)=>i>0&&(!/^\d{4}-\d{2}-\d{2},[0-9.]+,\d*$/.test(x)||x.slice(0,10)<input.from||x.slice(0,10)>input.through)))throw Error('history window');
 return {...p,evidenceDigest,ticker:row.symbol};
}
function execute(root,plan,input){
 if(fs.realpathSync(root)!==root||fs.readFileSync(path.join(root,'SCRATCH_ONLY'),'utf8')!=='A02-23 scratch admission\n'||blob(fs.readFileSync(importer))!=='22cc054c0cd3813269bce69a98141fb3c3bd0a49')throw Error('scratch importer pin');
 const tmp=fs.mkdtempSync(path.join(root,'.history-input-'));
 try{
  const watch=path.join(root,'watchlist.json');let tickers=fs.existsSync(watch)?JSON.parse(fs.readFileSync(watch)).tickers:[];if(!tickers.some(r=>r.ticker===plan.ticker)){tickers.push({ticker:plan.ticker});fs.writeFileSync(watch,JSON.stringify({tickers}));}
  const csv=path.join(tmp,'input.csv'),manifest=path.join(tmp,'manifest.json');fs.writeFileSync(csv,input.csv);fs.writeFileSync(manifest,input.manifest);
  const result=spawnSync('python3',['-c','import importlib.util,sys; from pathlib import Path; s=importlib.util.spec_from_file_location("existing",sys.argv[1]); m=importlib.util.module_from_spec(s);s.loader.exec_module(m);m.import_csv(Path(sys.argv[2]),sys.argv[3],sys.argv[4])',importer,root,csv,manifest],{encoding:'utf8',timeout:10000,maxBuffer:65536});
  if(result.status!==0)throw Error('existing importer rejected input');
  const file=path.join(root,'data/history',plan.ticker+'.json'),raw=fs.readFileSync(file);if(raw.length>1000000)throw Error('history output bound');const payload=JSON.parse(raw);if(payload.ticker!==plan.ticker||payload.redistributionPermitted!==true||!Array.isArray(payload.bars))throw Error('history readback');
  for(const line of input.csv.toString('utf8').trim().split(/\r?\n/).slice(1)){const [date,close,volume]=line.split(',');const b=payload.bars.find(x=>x.date===date);if(!b||b.close!==Math.round(Number(close)*1e8)/1e8||b.volume!==(volume===''?null:Number(volume)))throw Error('history observation readback');}
  return {resultDigest:sha(raw),payload,readbackVerified:true,status:'scratch_import_completed',executionAuthorized:false,publicationAuthorized:false};
 }finally{fs.rmSync(tmp,{recursive:true,force:true});}
}
module.exports={prepare,execute};
