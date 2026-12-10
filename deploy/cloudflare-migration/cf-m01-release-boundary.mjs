// CF-M01 pure proposal evaluator. No I/O, deployment or execution authorization.
export function classify(event,contract){
  const hold=reason=>({decision:"hold",reason,authorizesExecution:false});
  const result=(decision,reason)=>({decision,reason,authorizesExecution:false});
  const sha=x=>typeof x==="string"&&/^[0-9a-f]{40}$/.test(x)&&x!=="0".repeat(40);
  if(!event||typeof event!=="object"||Array.isArray(event))return hold("invalid_event");
  if(event.event==="pull_request")return result("review_only","existing_read_only_acceptance_only");
  if(event.event==="workflow_run")return hold("downstream_run_requires_independent_actual_deployment_evidence");
  if(event.event==="schedule"||event.event==="workflow_dispatch"){
    if(event.ref!=="refs/heads/main")return hold("nonproduction_operational_ref");
    return result("existing_operational_policy","preserve_current_schedule_or_manual_owner_policy");
  }
  if(event.event!=="push")return hold("unknown_event");
  if(event.ref!=="refs/heads/main"){
    if(typeof event.ref==="string"&&/^refs\/heads\/research\/[A-Za-z0-9._/-]+$/.test(event.ref))return result("review_only","nonproduction_branch");
    return hold("unrecognized_push_ref");
  }
  if(event.complete!==true||!sha(event.before)||!sha(event.after)||event.before===event.after||!Array.isArray(event.changes)||event.changes.length===0)return hold("incomplete_or_invalid_diff");
  if(!contract||contract.schemaVersion!==1||!sha(contract.baseCommit)||!sha(contract.stagingCommit)||!Array.isArray(contract.entries)||contract.entries.length!==84||contract.entries.some(x=>!x||typeof x.path!=="string"||!sha(x.sha)||x.mode!=="100644"))return hold("invalid_trusted_contract");
  if(event.before!==contract.baseCommit)return hold("base_requires_reacceptance");
  const pins=new Map(contract.entries.map(x=>[x.path,x]));
  if(pins.size!==contract.entries.length||pins.size===0)return hold("invalid_trusted_contract");
  const seen=new Set();
  for(const row of event.changes){
    if(!row||typeof row!=="object"||typeof row.path!=="string"||!row.path||row.path.startsWith("/")||row.path.includes("\\")||/[\x00-\x1f\x7f]/.test(row.path)||row.path.split("/").some(p=>p===""||p==="."||p==="..")||seen.has(row.path))return hold("invalid_or_duplicate_path");
    seen.add(row.path);
    const p=pins.get(row.path);
    if(!p)return hold("unreviewed_or_mixed_path");
    if(row.status!=="A"||row.oldSha!==null||row.oldMode!==null||row.newMode!==p.mode||row.newSha!==p.sha||!sha(row.newSha))return hold("changed_blob_or_nonaddition");
  }
  if(seen.size!==pins.size)return hold("partial_batch");
  return result("exact_research_batch_candidate","requires_separate_owner_approved_trigger_integration");
}
