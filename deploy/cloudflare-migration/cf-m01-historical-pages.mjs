// Historical receipt replay. No network, deployment or execution authority.
export function verifyHistoricalPages(x){
 const require=(v,m)=>{if(!v)throw Error(m)};
 const {run,job,artifact,contract,log}=x;
 const repository=y=>y?.id===1345480681&&typeof y.full_name==='string'&&y.full_name.toLowerCase()==='lordoftheidiot5/stockwatch';
 require(repository(run.repository)&&repository(run.head_repository)&&run.workflow_id===341638522&&run.path==='.github/workflows/pages.yml'&&run.head_branch==='main'&&run.status==='completed'&&run.conclusion==='success'&&Number.isSafeInteger(run.id)&&run.id>0&&Number.isSafeInteger(run.run_attempt)&&run.run_attempt>0&&/^[0-9a-f]{40}$/.test(run.head_sha),'run identity');
 require(x.jobCount===1&&job.run_id===run.id&&job.run_attempt===run.run_attempt&&job.head_sha===run.head_sha&&job.name==='deploy'&&job.status==='completed'&&job.conclusion==='success','job identity');
 let last=0;
 for(const name of ['Validate and build isolated public artifact','Run actions/upload-pages-artifact@v5','Run actions/deploy-pages@v5','Verify actual published files match this release']){
  const s=job.steps.filter(y=>y.name===name);require(s.length===1&&s[0].status==='completed'&&s[0].conclusion==='success'&&s[0].number>last,'step identity');last=s[0].number;
 }
 require(artifact.name==='github-pages'&&Number.isSafeInteger(artifact.id)&&artifact.id>0&&Number.isSafeInteger(artifact.size_in_bytes)&&artifact.size_in_bytes>0&&/^sha256:[0-9a-f]{64}$/.test(artifact.digest)&&artifact.workflow_run.id===run.id&&artifact.workflow_run.repository_id===1345480681&&artifact.workflow_run.head_repository_id===1345480681&&artifact.workflow_run.head_sha===run.head_sha&&artifact.workflow_run.head_branch==='main','artifact identity');
 require(contract.workflowBlob==='e476ba6029d8865536d6d433d209f81e3184186d'&&contract.verifierBlob==='7f906ab74da908d169528ecec6ca7dd13db0af32','reviewed source version');
 require(typeof log==='string'&&log.length<=16*1024*1024,'log bound');
 const lines=log.split(/\r?\n/).map(y=>y.replace(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z /,'').trim());
 const indices=s=>lines.map((l,i)=>l===s?i:-1).filter(i=>i>=0);
 const d=indices('##[group]Run actions/deploy-pages@v5'),v=indices('##[group]Run python scripts/verify_pages_release.py --attempts 12 --interval 10');
 require(d.length===1&&v.length===1&&v[0]>d[0],'step boundary');
 const deployment=lines.slice(d[0],v[0]),aid=deployment.flatMap(l=>{const m=/^"artifact_id": (\d+),?$/.exec(l);return m?[Number(m[1])]:[]}),version=deployment.flatMap(l=>{const m=/^"pages_build_version": "([a-f0-9]{40})",?$/.exec(l);return m?[m[1]]:[]});
 const created=deployment.indexOf('Created deployment for '+run.head_sha+', ID: '+run.head_sha);
 require(aid.length===1&&aid[0]===artifact.id&&version.length===1&&version[0]===run.head_sha&&created>=0&&deployment.indexOf('Reported success!')>created,'deployment identity');
 const next=lines.findIndex((l,i)=>i>v[0]&&l.startsWith('##[group]Run '));
 const success=lines.slice(v[0]+1,next<0?lines.length:next).filter(l=>l.startsWith('Stockwatch release verified: all '));
 require(success.length===1,'actual readback missing or ambiguous');
 const m=/^Stockwatch release verified: all (\d+) public HTML and application asset files exactly match deployed artifact; (\d+) excluded paths return 404\/410 (\{.*\})$/.exec(success[0]);require(m,'readback grammar');
 const pub=[...m[3].matchAll(/'([^']+)': \{'match': True, 'expectedSHA256': '([a-f0-9]{12})', 'actualSHA256': '([a-f0-9]{12})'\}/g)],priv=[...m[3].matchAll(/'([^']+)': \{'match': True, 'excluded': True, 'status': (404|410)\}/g)];
 const exact=(a,b)=>Array.isArray(a)&&a.length===b.length&&new Set(a).size===a.length&&new Set(b).size===b.length&&a.every(y=>b.includes(y));
 require([...m[3].matchAll(/'([^']+)': \{[^{}]*\}/g)].length===pub.length+priv.length&&pub.length===190&&priv.length===6&&pub.length===Number(m[1])&&priv.length===Number(m[2])&&exact(contract.publicPaths,pub.map(y=>y[1]))&&exact(contract.protectedPaths,priv.map(y=>y[1]))&&pub.every(y=>y[2]===y[3]),'readback inventory');
 return {decision:'historical_execution_evidence_candidate',authorizesExecution:false,runId:run.id,attempt:run.run_attempt,commit:run.head_sha,artifactId:artifact.id,publicReadbackReported:pub.length,protectedReadbackReported:priv.length,ignoredEarlierSuccesses:lines.slice(0,d[0]).filter(l=>l.startsWith('Stockwatch release verified: all ')).length,artifactBytesIndependentlyVerified:false};
}
