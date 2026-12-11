'use strict';
// Existing scanner completion hook: consume only approved retained bytes. No provider or timer.
const {digest}=require('../a02-23-platform-acceptance/scratch-store.cjs');
const {verify}=require('../a02-24-admission-lifecycle/lifecycle.cjs');
function existingCaller(lifecycle,cfg){
 if(cfg.mode!=='scratch_only'||!cfg.policyKey||typeof cfg.getWitness!=='function'||typeof cfg.saveWitness!=='function')throw Error('caller config');
 return function run(packet,retainedBytes){
  if(!verify(packet,cfg.policyKey)||!packet.body.retained)throw Error('signed retained caller');
  const current=lifecycle.read(cfg.getWitness());const w={generation:current.h.generation,digest:current.h.digest};
  const replay=current.s.cycles.find(c=>c.id===digest(packet.body));
  // Replay still validates exact bytes through lifecycle.cycle. Recovery follows the signed journal, not a second execution.
  const result=lifecycle.cycle(w,packet,cfg.policyKey,{retainedBytes,...cfg.scratchFault});
  if(replay&&!result.replayed)throw Error('caller replay mismatch');
  cfg.saveWitness({generation:result.generation,digest:result.digest});
  return {witness:{generation:result.generation,digest:result.digest},replayed:result.replayed===true,projection:lifecycle.projection(result),executionAuthorized:false};
 };
}
module.exports={existingCaller};
