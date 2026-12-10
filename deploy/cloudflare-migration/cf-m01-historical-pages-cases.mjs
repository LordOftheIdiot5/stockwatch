import {verifyHistoricalPages} from './cf-m01-historical-pages.mjs';
export function runCases(f){
 const clone=()=>JSON.parse(JSON.stringify(f)),out=[];
 const check=(name,mut,expected)=>{const x=clone();mut(x);let accepted=false;try{const y=verifyHistoricalPages(x);accepted=y.publicReadbackReported===190&&y.protectedReadbackReported===6&&y.ignoredEarlierSuccesses===2&&!y.authorizesExecution}catch{}out.push({name,pass:accepted===expected})};
 check('historical exact replay',()=>{},true);
 check('case-insensitive repository name',x=>x.run.repository.full_name=x.run.repository.full_name.toUpperCase(),true);
 for(const [name,mut] of [
 ['wrong numeric repo',x=>x.run.repository.id++],['wrong repo name',x=>x.run.repository.full_name='other/repo'],['wrong workflow',x=>x.run.workflow_id++],['wrong attempt',x=>x.job.run_attempt++],['wrong commit',x=>x.job.head_sha='a'.repeat(40)],['partial job inventory',x=>x.jobCount=2],['wrong artifact',x=>x.artifact.id++],['wrong artifact run',x=>x.artifact.workflow_run.id++],['bad digest',x=>x.artifact.digest='unknown'],['wrong source pin',x=>x.contract.verifierBlob='a'.repeat(40)],['fixture successes only',x=>x.log=x.log.split('\n').slice(0,-1).join('\n')],['missing deploy success',x=>x.log=x.log.replace('Reported success!','missing')],['duplicate verify command',x=>x.log+='\n##[group]Run python scripts/verify_pages_release.py --attempts 12 --interval 10'],['wrong protected path',x=>x.contract.protectedPaths.pop()],['wrong public path',x=>x.contract.publicPaths[0]='wrong.html'],['skipped deploy',x=>x.job.steps.find(s=>s.name==='Run actions/deploy-pages@v5').conclusion='skipped'],['duplicate actual success',x=>x.log+='\n'+x.log.split('\n').at(-1)]
 ])check(name,mut,false);
 return out;
}
