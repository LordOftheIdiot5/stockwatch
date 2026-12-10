import {readExactAttempt,reviewExactAttempt} from './cf-m01-exact-attempt.mjs';
export async function runCases(f){
 const clone=()=>JSON.parse(JSON.stringify(f)),results=[];
 const path='/repos/LordOfTheIdiot5/stockwatch/actions/runs/'+f.event.runId+'/attempts/'+f.event.attempt;
 const currentPath=path.split('/attempts/')[0];
 const transport=(x,mut)=>async u=>{
  if(u===path||u===currentPath)return x.run;
  const m=/\/jobs\?per_page=100&page=(\d+)$/.exec(u);
  if(!m)throw Error('unexpected endpoint');
  const n=Number(m[1]),d={total_count:x.jobs.length,jobs:x.jobs.slice((n-1)*100,n*100)};
  return mut?mut(d,n):d;
 };
 async function check(name,fn,expected=true){let got=false;try{got=await fn()===true}catch{}results.push({name,pass:got===expected})}
 async function positiveGate(x){const y=await reviewExactAttempt('production-health',x.event,transport(x));return y.decision==='executed_step_review_candidate'&&y.authorizesExecution===false}
 await check('historical exact attempt gate',()=>positiveGate(clone()));
 await check('repository capitalization',()=>{const x=clone();x.event.repository=x.event.repository.toUpperCase();x.run.repository.full_name=x.run.repository.full_name.toLowerCase();return positiveGate(x)});
 const more=(x,n)=>{const j=x.jobs[0];x.jobs=Array.from({length:n},(_,i)=>({...j,id:j.id+i,name:i===0?j.name:'extra-'+i}));return x};
 for(const n of [101,1000])await check(n+' jobs complete',async()=>{const x=more(clone(),n);return (await readExactAttempt(x.event,transport(x))).jobs.length===n});
 const mutations=[
 ['wrong event repo id',x=>x.event.repositoryId++],['wrong run repo id',x=>x.run.repository.id++],['wrong head repo id',x=>x.run.head_repository.id++],['wrong workflow id',x=>x.run.workflow_id++],['wrong event workflow id',x=>x.event.workflowId++],['unknown path',x=>x.event.workflowPath='other.yml'],['wrong attempt',x=>x.run.run_attempt++],['wrong job attempt',x=>x.jobs[0].run_attempt++],['wrong job SHA',x=>x.jobs[0].head_sha='a'.repeat(40)],['duplicate job',x=>x.jobs.push(x.jobs[0])],['zero SHA',x=>x.event.headSha='0'.repeat(40)],['non-main run',x=>x.run.head_branch='research/x'],['1001 jobs exceeds bound',x=>more(x,1001)]
 ];
 for(const [name,mut] of mutations)await check(name,async()=>{const x=clone();mut(x);await readExactAttempt(x.event,transport(x));return true},false);
 await check('short page',async()=>{const x=clone();await readExactAttempt(x.event,transport(x,d=>({...d,total_count:d.total_count+1})));return true},false);
 await check('second page count drift',async()=>{const x=more(clone(),101);await readExactAttempt(x.event,transport(x,(d,n)=>n===2?{...d,total_count:102}:d));return true},false);
 await check('attempt changes during read',async()=>{const x=clone(),get=transport(x);let reads=0;await readExactAttempt(x.event,async u=>{const d=await get(u);return u===path&&++reads===2?{...d,conclusion:'failure'}:d});return true},false);
 await check('transport failure held',async()=>{const y=await reviewExactAttempt('production-health',clone().event,async()=>{throw Error('offline')});return y.decision==='hold'&&!y.authorizesExecution});
 await check('skipped job held',async()=>{const x=clone();x.jobs[0].conclusion='skipped';const y=await reviewExactAttempt('production-health',x.event,transport(x));return y.decision==='hold'});
 await check('older exact attempt allowed for historical read only',async()=>{
  const x=clone(),get=transport(x);
  const historical=await readExactAttempt(x.event,get);
  const current=await reviewExactAttempt('production-health',x.event,async u=>u===currentPath?{...x.run,run_attempt:x.run.run_attempt+1}:get(u));
  return historical.run.run_attempt===x.event.attempt&&current.decision==='hold';
 });
 await check('latest run changes during collection',async()=>{
  const x=clone(),get=transport(x);let reads=0;
  const current=await reviewExactAttempt('production-health',x.event,async u=>u===currentPath&&++reads===2?{...x.run,run_attempt:x.run.run_attempt+1}:get(u));
  return current.decision==='hold';
 });
 await check('latest run pending',async()=>{
  const x=clone(),get=transport(x);
  const current=await reviewExactAttempt('production-health',x.event,async u=>u===currentPath?{...x.run,status:'in_progress',conclusion:null}:get(u));
  return current.decision==='hold';
 });
 await check('latest run outcome mismatch',async()=>{
  const x=clone(),get=transport(x);
  const current=await reviewExactAttempt('production-health',x.event,async u=>u===currentPath?{...x.run,conclusion:'failure'}:get(u));
  return current.decision==='hold';
 });
 await check('unrecognized origin failure alert held',async()=>{
  const x=clone();x.run.event='repository_dispatch';x.run.conclusion='failure';
  return (await reviewExactAttempt('workflow-alert',x.event,transport(x))).decision==='hold';
 });
 await check('recognized origin failure alert preserved',async()=>{
  const x=clone();x.run.conclusion='failure';
  return (await reviewExactAttempt('workflow-alert',x.event,transport(x))).decision==='failure_review_candidate';
 });
 const archive=x=>{
  x.event.workflowPath=x.run.path='.github/workflows/private-observation-archive.yml';
  x.event.workflowId=x.run.workflow_id=421820942;
  x.run.name='Private daily observation archive';x.run.event='schedule';
  return x;
 };
 const failed=(x,conclusion='cancelled')=>{x.run.conclusion=conclusion;x.jobs=[];return x};
 const diagnostic=(y,expected)=>y.decision===expected&&y.authorizesExecution===false&&y.operationalEffectVerified===false&&y.jobEvidence==='not_requested_failure_diagnostic';
 for(const conclusion of ['cancelled','startup_failure','timed_out']){
  await check('zero-job '+conclusion+' incident preserved',async()=>{
   const x=failed(clone(),conclusion);return diagnostic(await reviewExactAttempt('workflow-alert',x.event,transport(x)),'failure_review_candidate');
  });
  await check('zero-job '+conclusion+' archive diagnostic preserved',async()=>{
   const x=failed(archive(clone()),conclusion);return diagnostic(await reviewExactAttempt('d1-archive-health',x.event,transport(x)),'archive_health_review_candidate');
  });
 }
 await check('failure diagnostics do not depend on jobs endpoint',async()=>{
  const x=failed(clone()),get=transport(x);let calls=0;
  const y=await reviewExactAttempt('workflow-alert',x.event,async u=>{if(u.includes('/jobs?')){calls++;throw Error('jobs API unavailable')}return get(u)});
  return calls===0&&diagnostic(y,'failure_review_candidate');
 });
 await check('success cannot bypass job inventory',async()=>{
  const x=clone();x.jobs=[];
  return (await reviewExactAttempt('production-health',x.event,transport(x))).decision==='hold';
 });
 await check('cancelled operational consumer held',async()=>{
  const x=failed(clone());
  return (await reviewExactAttempt('production-health',x.event,transport(x))).decision==='hold';
 });
 await check('diagnostic latest rerun race held',async()=>{
  const x=failed(clone()),get=transport(x);let reads=0;
  return (await reviewExactAttempt('workflow-alert',x.event,async u=>u===currentPath&&++reads===2?{...x.run,run_attempt:x.run.run_attempt+1}:get(u))).decision==='hold';
 });
 await check('failure attempt metadata unavailable held',async()=>{
  const x=failed(clone()),get=transport(x);
  return (await reviewExactAttempt('workflow-alert',x.event,async u=>{if(u===path)throw Error('metadata unavailable');return get(u)})).decision==='hold';
 });
 await check('unknown archive conclusion held',async()=>{
  const x=failed(archive(clone()),'unrecognized');
  return (await reviewExactAttempt('d1-archive-health',x.event,transport(x))).decision==='hold';
 });
 await check('diagnostic wrong workflow name held',async()=>{
  const x=failed(clone());x.run.name='Not Pages';
  return (await reviewExactAttempt('workflow-alert',x.event,transport(x))).decision==='hold';
 });
 await check('diagnostic wrong numeric identity held',async()=>{
  const x=failed(clone());x.run.repository.id++;
  return (await reviewExactAttempt('workflow-alert',x.event,transport(x))).decision==='hold';
 });
 await check('intentional no-op not an incident',async()=>{
  const x=clone();x.run.conclusion='success';
  return (await reviewExactAttempt('workflow-alert',x.event,transport(x))).decision==='hold';
 });
 return results;
}
