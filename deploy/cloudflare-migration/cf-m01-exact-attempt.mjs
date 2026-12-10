// Offline integration candidate: transport and event origin must be authenticated by caller.
// No HTTP implementation, credentials, operational execution or authorization.
import {reviewCompletion} from './cf-m01-completion-gate.mjs';
const REPO='LordOfTheIdiot5/stockwatch',RID=1345480681;
const IDS=Object.freeze({'.github/workflows/scan.yml':341635782,'.github/workflows/pages.yml':341638522,'.github/workflows/esef-bulk-fundamentals.yml':437051527,'.github/workflows/open-data.yml':416787073,'.github/workflows/production-health.yml':424368336,'.github/workflows/private-exchange-archive.yml':420598246,'.github/workflows/private-observation-archive.yml':421820942,'.github/workflows/delayed-exchange.yml':420583329});
const positive=n=>Number.isSafeInteger(n)&&n>0;
const sha=s=>typeof s==='string'&&/^[0-9a-f]{40}$/.test(s)&&s!=='0'.repeat(40);
const sameName=s=>typeof s==='string'&&s.toLowerCase()===REPO.toLowerCase();
const sameRepo=x=>x?.id===RID&&sameName(x.full_name);
const copy=x=>JSON.parse(JSON.stringify(x));
function ensure(v,m){if(!v)throw Error(m)}
function checkEvent(e){
 ensure(e?.type==='workflow_run'&&e.action==='completed'&&e.repositoryId===RID&&sameName(e.repository)&&positive(e.runId)&&positive(e.attempt)&&sha(e.headSha)&&Object.hasOwn(IDS,e.workflowPath)&&e.workflowId===IDS[e.workflowPath],'event identity');
}
function checkRun(e,r){
 ensure(r?.id===e.runId&&r.run_attempt===e.attempt&&r.head_sha===e.headSha&&r.path===e.workflowPath&&r.workflow_id===e.workflowId&&sameRepo(r.repository)&&sameRepo(r.head_repository)&&r.head_branch==='main'&&r.status==='completed','run identity');
}
export async function readExactAttempt(event,get){
 const e=copy(event);checkEvent(e);
 const path='/repos/'+REPO+'/actions/runs/'+e.runId+'/attempts/'+e.attempt;
 const run=copy(await get(path));checkRun(e,run);
 const jobs=[],seen=new Set();let total=null;
 for(let page=1;page<=10;page++){
  const d=copy(await get(path+'/jobs?per_page=100&page='+page));
  ensure(Number.isSafeInteger(d?.total_count)&&d.total_count>0&&d.total_count<=1000&&Array.isArray(d.jobs),'page shape');
  if(total===null)total=d.total_count;
  ensure(d.total_count===total&&d.jobs.length===Math.min(100,total-jobs.length),'incomplete page');
  for(const j of d.jobs){
   ensure(positive(j?.id)&&!seen.has(j.id)&&j.run_id===run.id&&j.run_attempt===run.run_attempt&&j.head_sha===run.head_sha,'job identity');
   seen.add(j.id);jobs.push(j);
  }
  if(jobs.length===total)break;
 }
 ensure(jobs.length===total,'incomplete inventory');
 const last=copy(await get(path));checkRun(e,last);
 ensure(last.conclusion===run.conclusion&&last.event===run.event&&last.name===run.name,'attempt changed');
 return {event:e,run,jobs,inventory:{complete:true,runId:run.id,attempt:run.run_attempt,totalCount:total}};
}
const failureConclusions=new Set(['failure','timed_out','cancelled','action_required','startup_failure','stale']);
const recognizedOrigins=new Set(['push','schedule','workflow_dispatch','workflow_run']);
const diagnosticConsumer=c=>c==='workflow-alert'||c==='d1-archive-health';
function consistentRun(e,r,expected){
 checkRun(e,r);
 ensure(r.conclusion===expected.conclusion&&r.event===expected.event&&r.name===expected.name,'latest run changed');
}
function normalizeIdentity(x){
 x.event.repository=REPO;
 x.run.repository.full_name=REPO;x.run.head_repository.full_name=REPO;
 return x;
}
// A failed or cancelled run can legitimately finish before any job starts.
// Diagnostic metadata is not proof of an executed job, acquisition or write.
// Avoid consulting jobs at all in this narrowly scoped failure branch.
async function reviewFailureDiagnostic(consumer,e,first,currentPath,get){
 const attemptPath=currentPath+'/attempts/'+e.attempt;
 const run=copy(await get(attemptPath));consistentRun(e,run,first);
 const last=copy(await get(currentPath));consistentRun(e,last,run);
 ensure(recognizedOrigins.has(run.event)&&failureConclusions.has(run.conclusion),'unsupported failure context');
 const decision=reviewCompletion({consumer,...normalizeIdentity({event:e,run})});
 return {...decision,jobEvidence:'not_requested_failure_diagnostic',operationalEffectVerified:false};
}
export async function reviewExactAttempt(consumer,event,get){
 try{
  const e=copy(event);checkEvent(e);
  const currentPath='/repos/'+REPO+'/actions/runs/'+e.runId;
  const first=copy(await get(currentPath));checkRun(e,first);
  if(diagnosticConsumer(consumer)){
   if(failureConclusions.has(first.conclusion))return await reviewFailureDiagnostic(consumer,e,first,currentPath,get);
   ensure(first.conclusion==='success'||first.conclusion==='skipped'||first.conclusion==='neutral','unknown diagnostic conclusion');
  }
  const x=await readExactAttempt(e,get);
  const last=copy(await get(currentPath));checkRun(e,last);
  for(const current of [first,last]){
   ensure(current.conclusion===x.run.conclusion&&current.event===x.run.event&&current.name===x.run.name,'latest run changed');
  }
  ensure(['push','schedule','workflow_dispatch','workflow_run'].includes(x.run.event),'unsupported origin event');
  // Normalize only after numeric identity checks. Never relax the old gate's other checks.
  return reviewCompletion({consumer,...normalizeIdentity(x)});
 }catch{return {decision:'hold',reason:'attempt_evidence_unavailable_or_invalid',authorizesExecution:false};}
}
