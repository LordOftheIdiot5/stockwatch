import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {normalizeIssuer} from '../scripts/shared-edgar.mjs';
import {summarizeFilingHistory} from '../scripts/shared-sec-filing-history.mjs';

const load=path=>JSON.parse(readFileSync(new URL('../'+path,import.meta.url),'utf8'));
const empty=()=>({observations:0,exactPeriods:0,singleFilingDay:0,multipleFilingDays:0,consistentAcrossDays:0,differentAcrossDays:0,ambiguousSameDay:0});
function independent(rows,cutoff){
 const eligible=rows.filter(r=>r.filed<=cutoff),out=empty(),byPeriod=new Map();
 out.observations=eligible.length;
 for(const r of eligible){
  const key=JSON.stringify([r.tag,r.unit,r.start,r.end]);
  const list=byPeriod.get(key)??[];list.push(r);byPeriod.set(key,list);
 }
 out.exactPeriods=byPeriod.size;
 for(const list of byPeriod.values()){
  const days=new Set(list.map(r=>r.filed));
  out[days.size===1?'singleFilingDay':'multipleFilingDays']++;
  let conflict=false;
  for(const d of days)if(new Set(list.filter(r=>r.filed===d).map(r=>r.value)).size>1)conflict=true;
  if(conflict)out.ambiguousSameDay++;
  else if(days.size>1)out[new Set(list.map(r=>r.value)).size===1?'consistentAcrossDays':'differentAcrossDays']++;
 }
 return out;
}
test('all retained issuer filing histories match independent cutoff grouping and manifest',()=>{
 const index=load('data/sec-companyfacts/index.json'),entries=Object.entries(index.issuers);
 assert.ok(entries.length>0);
 const latest=empty(),historical=empty(),ids=new Set();
 let historicalIssuers=0;
 for(const [cik,meta] of entries){
  const snapshot=normalizeIssuer(index,load(meta.path),cik);
  assert.equal(snapshot.observations.length,meta.records);
  for(const row of snapshot.observations){assert.ok(!ids.has(row.id));ids.add(row.id);}
  const date=snapshot.lastSuccess.slice(0,10);
  for(const [cutoff,total] of [[date,latest],['2024-12-31',historical]]){
   if(cutoff>date)continue;
   if(total===historical)historicalIssuers++;
   const result=summarizeFilingHistory(snapshot,{asOf:cutoff});
   assert.equal(result.asOf,cutoff);
   assert.deepEqual(result.counts,independent(snapshot.observations,cutoff));
   for(const k of Object.keys(total))total[k]+=result.counts[k];
  }
 }
 assert.equal(latest.observations,entries.reduce((sum,[,m])=>sum+m.records,0));
 assert.equal(ids.size,latest.observations);
 assert.ok(historicalIssuers>0&&historical.observations>0);
 assert.ok(historical.observations<=latest.observations);
 assert.ok(historical.exactPeriods<=latest.exactPeriods);
 console.log(JSON.stringify({issuers:entries.length,historicalIssuers,latest,historical}));
});
