// Use the accepted archive adapter against an ephemeral real SQLite database.
import {DatabaseSync} from 'node:sqlite';
import {readFileSync} from 'node:fs';
import {archiveIndexPlan,indexArchiveReceipt} from './nordl-archive-index-cf01.mjs';

export async function rehearse(key,bytes){
 const plan=archiveIndexPlan(key,bytes);
 const sql=readFileSync(new URL('../docs/nordl-schema/0004_archive_verification.sql',import.meta.url),'utf8');
 const local=new DatabaseSync(':memory:');
 try{
  local.exec('PRAGMA foreign_keys=ON;');local.exec(sql);local.exec(sql);
  const db={
   prepare:statement=>({bind:(...args)=>({statement,args})}),
   batch:async statements=>{
    local.exec('BEGIN');
    try{for(const s of statements)local.prepare(s.statement).run(...s.args);local.exec('COMMIT');}
    catch(e){local.exec('ROLLBACK');throw e;}
    return statements.map(()=>({success:true}));
   }
  };
  const store={get:async k=>k===key?bytes:null};
  await indexArchiveReceipt(key,{store,db});
  await indexArchiveReceipt(key,{store,db});
  const run=local.prepare('SELECT verified_objects,verified_bytes FROM nordl_archive_verification_runs WHERE receipt_sha=?').get(plan.sha);
  const count=local.prepare('SELECT count(*) AS n FROM nordl_archive_verification_runs').get().n;
  const datasets=local.prepare('SELECT count(*) AS n, sum(verified_bytes) AS bytes, count(verified_bytes) AS verified FROM nordl_archive_verification_datasets WHERE receipt_sha=?').get(plan.sha);
  const scanner=local.prepare("SELECT DISTINCT status FROM nordl_archive_verification_datasets WHERE dataset=? AND receipt_sha=? ORDER BY status").all('scanner-observations',plan.sha).map(x=>x.status);
  const expected=JSON.parse(new TextDecoder().decode(bytes));
  if(count!==1||datasets.n!==plan.rows.length||datasets.bytes!==run.verified_bytes||datasets.verified!==run.verified_objects||run.verified_objects!==expected.verifiedObjects||run.verified_bytes!==expected.verifiedBytes||JSON.stringify(scanner)!==JSON.stringify(expected.scannerRetentionStatuses)||local.prepare('PRAGMA foreign_key_check').all().length||local.prepare('PRAGMA integrity_check').get().integrity_check!=='ok')throw Error('rehearsal_readback_mismatch');
  return {status:'rehearsal_passed',indexedRuns:count,indexedDatasetRows:datasets.n,verifiedObjects:run.verified_objects,verifiedBytes:run.verified_bytes,scannerRetentionStatuses:scanner,replayVerified:true,productionD1Written:false,publicPublication:false};
 }finally{local.close();}
}
async function main(){
 let input='';for await(const chunk of process.stdin){input+=chunk;if(input.length>100000)throw Error('input_bound');}
 const x=JSON.parse(input);if(typeof x.key!=='string'||typeof x.receipt!=='string')throw Error('input_schema');
 const raw=Buffer.from(x.receipt,'base64');
 if(process.argv[2]==='--plan'){
  await rehearse(x.key,raw);
  console.log(JSON.stringify(archiveIndexPlan(x.key,raw)));
 }else if(process.argv.length===2)console.log(JSON.stringify(await rehearse(x.key,raw)));
 else throw Error('unsupported_mode');
}
try{await main();}catch{console.error('archive_index_rehearsal_failed');process.exitCode=1;}
