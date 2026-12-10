// Review-only preflight for a protected controller. Never execute code from the candidate.
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {classify} from './cf-m01-release-boundary.mjs';
import {parseRawDiff} from './cf-m01-git-diff.mjs';
const REPO='lordoftheidiot5/stockwatch',RID=1345480681;
const oid=x=>typeof x==='string'&&/^[0-9a-f]{40}$/.test(x)&&x!=='0'.repeat(40);
const hold=reason=>({decision:'hold',reason,authorizesExecution:false});
const frozen=Object.freeze({contractBlob:'ba02366556b1402c6e29909cf3960a4eba44b3c4',baseCommit:'aced81779b028d26ec842e3eaa6b1d37a1b309a7',baseTree:'e635c596ac6b61d7ac111987ec2272d7850b9630',stagingCommit:'0c88057b604086e90361027256cc36366e0a1926',stagingTree:'850ac3f0557ac851f14a5ef540347479485dc376'});
const gitBlob=bytes=>createHash('sha1').update('blob '+bytes.length+'\0').update(bytes).digest('hex');
// Internal evidence core. The trust parameter MUST come from protected reviewed code,
// not event payload, candidate checkout, environment override or remote response.
export function reviewPinnedPush({cwd,eventName,event,checkoutSha,contractBytes,trust}){
 try{
  if(eventName!=='push'||event?.ref!=='refs/heads/main'||event.repository?.id!==RID||typeof event.repository.full_name!=='string'||event.repository.full_name.toLowerCase()!==REPO||event.created!==false||event.deleted!==false||event.forced!==false||!oid(event.before)||!oid(event.after)||event.before===event.after||checkoutSha!==event.after)return hold('invalid_push_context');
  if(!trust||!['contractBlob','baseCommit','baseTree','stagingCommit','stagingTree'].every(k=>oid(trust[k])))return hold('invalid_reviewed_pins');
  if(event.before!==trust.baseCommit)return hold('base_requires_reacceptance');
  if(!Buffer.isBuffer(contractBytes)||contractBytes.length>128*1024)return hold('invalid_contract_bytes');
  const bytes=Buffer.from(contractBytes);
  if(gitBlob(bytes)!==trust.contractBlob)return hold('unreviewed_contract');
  const contract=JSON.parse(bytes.toString('utf8'));
  if(contract.baseCommit!==trust.baseCommit||contract.stagingCommit!==trust.stagingCommit)return hold('contract_identity_mismatch');
  // Linux controller, trusted local object store and executable; no lazy fetch or replacement objects.
  const git=(...args)=>execFileSync('/usr/bin/git',['-c','protocol.allow=never','-c','core.hooksPath=/dev/null','-c','core.fsmonitor=false',...args],{cwd,env:{PATH:'/usr/bin:/bin',HOME:'/nonexistent',LANG:'C.UTF-8',GIT_CONFIG_NOSYSTEM:'1',GIT_CONFIG_GLOBAL:'/dev/null',GIT_NO_LAZY_FETCH:'1',GIT_NO_REPLACE_OBJECTS:'1',GIT_TERMINAL_PROMPT:'0',GIT_OPTIONAL_LOCKS:'0'},maxBuffer:16*1024*1024,timeout:15000,stdio:['ignore','pipe','pipe']});
  const str=(...args)=>git(...args).toString('utf8').trim();
  if(str('rev-parse','--show-object-format')!=='sha1'||str('rev-parse','--is-shallow-repository')!=='false')return hold('unsupported_object_store');
  for(const id of [event.before,event.after])if(str('cat-file','-t',id)!=='commit')return hold('not_commit');
  git('merge-base','--is-ancestor',event.before,event.after);
  const beforeTree=str('rev-parse','--verify',event.before+'^{tree}');
  const afterTree=str('rev-parse','--verify',event.after+'^{tree}');
  if(beforeTree!==trust.baseTree||afterTree!==trust.stagingTree)return hold('unreviewed_actual_tree');
  const changes=parseRawDiff(git('diff','--raw','-z','--no-abbrev','--no-renames','--no-ext-diff','--no-textconv',event.before,event.after,'--'));
  const result=classify({event:'push',ref:event.ref,before:event.before,after:event.after,complete:true,changes},contract);
  return {...result,beforeTree,afterTree,verifiedChanges:changes.length,contractBlob:trust.contractBlob,authorizesExecution:false};
 }catch{return hold('local_git_evidence_unavailable_or_invalid');}
}
// Fixed historical review pins. Main advancement deliberately causes HOLD.
// No caller-supplied pins accepted through this entry point.
export function reviewFrozenFinancePush({cwd,eventName,event,checkoutSha,contractBytes}){
 return reviewPinnedPush({cwd,eventName,event,checkoutSha,contractBytes,trust:frozen});
}
