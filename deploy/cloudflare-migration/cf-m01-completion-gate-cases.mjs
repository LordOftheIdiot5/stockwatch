import {reviewCompletion} from './cf-m01-completion-gate.mjs';
const testRepo='LordOfTheIdiot5/stockwatch',testSha='a'.repeat(40);
const config={
 'production-health':['.github/workflows/pages.yml','Deploy dashboard','deploy',['Validate and build isolated public artifact','Run actions/upload-pages-artifact@v5','Run actions/deploy-pages@v5','Verify actual published files match this release']],
 'esef-bulk':['.github/workflows/scan.yml','Scan','scan',['Scan','Commit results without overwriting other refresh jobs']],
 'esef-public':['.github/workflows/esef-bulk-fundamentals.yml','ESEF annual fundamentals pilot','research',['Resume bounded acquisition (main only, private archive)']]
};
function fixture(consumer='production-health'){
 const [path,name,job,steps]=config[consumer];
 return {consumer,event:{type:'workflow_run',action:'completed',runId:123,attempt:2,headSha:testSha,repository:testRepo,workflowPath:path},run:{id:123,run_attempt:2,head_sha:testSha,repository:{full_name:testRepo},head_repository:{full_name:testRepo},head_branch:'main',path,name,event:'push',status:'completed',conclusion:'success'},inventory:{complete:true,runId:123,attempt:2,totalCount:1},jobs:[{id:456,run_id:123,run_attempt:2,head_sha:testSha,name:job,status:'completed',conclusion:'success',steps:steps.map((name,i)=>({name,number:i+1,status:'completed',conclusion:'success'}))}]};
}
const mutate=(fn,c)=>()=>{const x=fixture(c);fn(x);return x};
const ok='executed_step_review_candidate',no='hold';
export const cases=[
 ['pages execution',()=>fixture(),ok],['scan execution',()=>fixture('esef-bulk'),ok],['esef execution',()=>fixture('esef-public'),ok],
 ['main schedule',()=>({event:{type:'schedule',ref:'refs/heads/main'}}),'existing_operational_policy'],
 ['main manual',()=>({event:{type:'workflow_dispatch',ref:'refs/heads/main'}}),'existing_operational_policy'],
 ['research manual',()=>({event:{type:'workflow_dispatch',ref:'refs/heads/research/x'}}),no],
 ['missing event',()=>({}),no],
 ['wrong repo',mutate(x=>x.run.head_repository.full_name='other/repo'),no],
 ['wrong event repo',mutate(x=>x.event.repository='other/repo'),no],
 ['wrong branch',mutate(x=>x.run.head_branch='research/x'),no],
 ['wrong attempt',mutate(x=>x.event.attempt=1),no],
 ['wrong event SHA',mutate(x=>x.event.headSha='b'.repeat(40)),no],
 ['wrong path',mutate(x=>x.event.workflowPath='wrong'),no],
 ['wrong run ID',mutate(x=>x.event.runId=124),no],
 ['zero SHA',mutate(x=>x.event.headSha=x.run.head_sha='0'.repeat(40)),no],
 ['PR upstream',mutate(x=>x.run.event='pull_request'),no],
 ['wrong upstream',mutate(x=>x.run.name='Scan'),no],
 ['failed run',mutate(x=>x.run.conclusion='failure'),no],
 ['partial API inventory',mutate(x=>x.inventory.complete=false),no],
 ['wrong count',mutate(x=>x.inventory.totalCount=2),no],
 ['stale inventory',mutate(x=>x.inventory.attempt=1),no],
 ['stale job',mutate(x=>x.jobs[0].run_attempt=1),no],
 ['wrong job SHA',mutate(x=>x.jobs[0].head_sha='b'.repeat(40)),no],
 ['duplicate job',mutate(x=>{x.jobs.push({...x.jobs[0]});x.inventory.totalCount=2}),no],
 ['ambiguous job',mutate(x=>{x.jobs.push({...x.jobs[0],id:457});x.inventory.totalCount=2}),no],
 ['successful no-op',mutate(x=>x.jobs[0].conclusion='skipped'),no],
 ['skipped deployment',mutate(x=>x.jobs[0].steps[2].conclusion='skipped'),no],
 ['missing readback',mutate(x=>x.jobs[0].steps.pop()),no],
 ['failed readback',mutate(x=>x.jobs[0].steps[3].conclusion='failure'),no],
 ['duplicate step name',mutate(x=>x.jobs[0].steps.push({...x.jobs[0].steps[2],number:9})),no],
 ['duplicate step number',mutate(x=>x.jobs[0].steps[2].number=2),no],
 ['wrong step order',mutate(x=>{x.jobs[0].steps[3].number=1;x.jobs[0].steps[0].number=9}),no],
 ['skipped scan',mutate(x=>x.jobs[0].steps[0].conclusion='skipped','esef-bulk'),no],
 ['skipped ESEF acquisition',mutate(x=>x.jobs[0].steps[0].conclusion='skipped','esef-public'),no],
 ['failed archive remains reviewable',mutate(x=>{x.consumer='d1-archive-health';x.event.workflowPath=x.run.path='.github/workflows/private-observation-archive.yml';x.run.name='Private daily observation archive';x.run.conclusion='failure'}),'archive_health_review_candidate'],
 ['failure alert preserved',mutate(x=>{x.consumer='workflow-alert';x.run.conclusion='failure'}),'failure_review_candidate'],
 ['skipped not failure alert',mutate(x=>{x.consumer='workflow-alert';x.run.conclusion='skipped'}),no],
 ['success not failure alert',mutate(x=>x.consumer='workflow-alert'),no],
 ['unknown alert source',mutate(x=>{x.consumer='workflow-alert';x.run.conclusion='failure';x.event.workflowPath=x.run.path='wrong'}),no],
 ['unknown consumer',mutate(x=>x.consumer='constructor'),no]
];
export function runCases(){return cases.map(([name,make,expected])=>{const x=make(),before=JSON.stringify(x),y=reviewCompletion(x);return {name,decision:y.decision,pass:y.decision===expected&&!y.authorizesExecution&&JSON.stringify(x)===before};});}
