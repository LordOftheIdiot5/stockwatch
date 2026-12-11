'use strict';
const {digest}=require('../a02-23-platform-acceptance/scratch-store.cjs');
// Only coverage metadata revisions, never market observations or provider success.
function revisions(previous,next,priorPins,pins){
 if(!previous)return [];
 if(!priorPins||!pins)throw Error('revision provenance');
 const by=new Map(previous.rows.map(r=>[r.id,r]));const out=[];
 for(const row of next.rows){const before=by.get(row.id);if(!before)throw Error('revision subject');
  for(const [cap,now] of Object.entries(row.capabilities)){const old=before.capabilities[cap];if(!old)throw Error('revision capability');if(old.fingerprint===now.fingerprint)continue;
   const observationId=digest(['retained_scanner_coverage',row.id,cap]);
   const priorRevision=digest([observationId,old.fingerprint,priorPins.inventoryBlob]);
   const revisionId=digest([observationId,now.fingerprint,pins.inventoryBlob]);
   out.push({observationId,priorRevision,revisionId,subjectId:row.id,capability:cap,priorBlob:priorPins.inventoryBlob,sourceBlob:pins.inventoryBlob,priorFingerprint:old.fingerprint,fingerprint:now.fingerprint,executionAuthorized:false,publicationAuthorized:false});
  }
 }
 if(new Set(out.map(r=>r.revisionId)).size!==out.length||out.length!==Object.values(next.changes).reduce((a,b)=>a+b,0))throw Error('revision count');
 return out;
}
module.exports={revisions};
