// Advisory only. Trusted event/API inputs required; never grants execution authority.
const repo='LordOfTheIdiot5/stockwatch';
const policies={
 'production-health':['.github/workflows/pages.yml','Deploy dashboard','deploy',['push','workflow_dispatch'],['Validate and build isolated public artifact','Run actions/upload-pages-artifact@v5','Run actions/deploy-pages@v5','Verify actual published files match this release']],
 'esef-bulk':['.github/workflows/scan.yml','Scan','scan',['push','schedule','workflow_dispatch'],['Scan','Commit results without overwriting other refresh jobs']],
 'esef-public':['.github/workflows/esef-bulk-fundamentals.yml','ESEF annual fundamentals pilot','research',['push','schedule','workflow_dispatch','workflow_run'],['Resume bounded acquisition (main only, private archive)']]
};
const monitored={'Scan':'.github/workflows/scan.yml','Deploy dashboard':'.github/workflows/pages.yml','Refresh official open data':'.github/workflows/open-data.yml','Stockwatch production health':'.github/workflows/production-health.yml','Private exchange archive':'.github/workflows/private-exchange-archive.yml','Private daily observation archive':'.github/workflows/private-observation-archive.yml','Official delayed exchange availability':'.github/workflows/delayed-exchange.yml'};
const id=n=>Number.isSafeInteger(n)&&n>0;
const oid=s=>typeof s==='string'&&/^[a-f0-9]{40}$/.test(s)&&s!=='0'.repeat(40);
const success=x=>x?.status==='completed'&&x?.conclusion==='success';
const result=(decision,reason)=>({decision,reason,authorizesExecution:false});
const hold=reason=>result('hold',reason);
export function reviewCompletion(input){
 if(!input||typeof input!=='object')return hold('missing_input');
 const {consumer,event,run,jobs,inventory}=input;
 if(event?.type==='schedule'||event?.type==='workflow_dispatch')return event.ref==='refs/heads/main'?result('existing_operational_policy','separate_owner_policy'):hold('non_main_ref');
 if(event?.type!=='workflow_run'||event.action!=='completed'||!run)return hold('invalid_completion_context');
 if(!id(run.id)||!id(run.run_attempt)||!oid(run.head_sha)||event.runId!==run.id||event.attempt!==run.run_attempt||event.headSha!==run.head_sha||event.repository!==repo||run.repository?.full_name!==repo||run.head_repository?.full_name!==repo||run.head_branch!=='main'||run.status!=='completed'||event.workflowPath!==run.path)return hold('unbound_or_nonproduction_run');
 if(consumer==='workflow-alert'){
  if(!Object.hasOwn(monitored,run.name)||monitored[run.name]!==run.path||run.event==='pull_request')return hold('unrecognized_alert_source');
  return ['failure','timed_out','cancelled','action_required','startup_failure','stale'].includes(run.conclusion)?result('failure_review_candidate','preserve_incident_review'):hold('not_confirmed_failure');
 }
 if(consumer==='d1-archive-health'){
  if(run.path!=='.github/workflows/private-observation-archive.yml'||run.name!=='Private daily observation archive'||!['push','schedule','workflow_dispatch'].includes(run.event))return hold('wrong_archive_source');
  return result('archive_health_review_candidate','read_only_diagnostic_not_write_proof');
 }
 const p=Object.hasOwn(policies,consumer)?policies[consumer]:null;
 if(!p||run.path!==p[0]||run.name!==p[1]||!p[3].includes(run.event))return hold('wrong_upstream');
 if(!success(run))return hold('upstream_not_success');
 if(inventory?.complete!==true||inventory.runId!==run.id||inventory.attempt!==run.run_attempt||!Array.isArray(jobs)||inventory.totalCount!==jobs.length||!jobs.length)return hold('incomplete_job_inventory');
 const seen=new Set();
 for(const j of jobs){if(!j||!id(j.id)||seen.has(j.id)||j.run_id!==run.id||j.run_attempt!==run.run_attempt||j.head_sha!==run.head_sha)return hold('unbound_or_duplicate_job');seen.add(j.id);}
 const matched=jobs.filter(j=>j.name===p[2]);
 if(matched.length!==1||!success(matched[0])||!Array.isArray(matched[0].steps))return hold('operational_job_not_success');
 const steps=matched[0].steps,nums=new Set();
 for(const s of steps){if(!s||!id(s.number)||nums.has(s.number)||typeof s.name!=='string')return hold('invalid_step_inventory');nums.add(s.number);}
 let previous=0;
 for(const name of p[4]){const found=steps.filter(s=>s.name===name);if(found.length!==1||!success(found[0])||found[0].number<=previous)return hold('required_step_missing_skipped_or_unordered');previous=found[0].number;}
 return result('executed_step_review_candidate',consumer==='production-health'?'publication_and_readback_steps_reported_success':'operational_step_reported_success_not_new_data');
}
