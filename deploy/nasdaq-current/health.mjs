// Public aggregate freshness only; never expose private error text or source records.
const date=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:\d{2})$/.test(s)?Date.parse(s):NaN;
export function displayHealth(snapshot,status,now,targetCount,rows){
 const checked=date(snapshot?.checkedAt),attempt=date(status?.checkedAt);
 const valid=t=>Number.isFinite(t)&&t<=now+120000&&now-t<=48*3600000;
 const age=valid(checked)?Math.max(0,Math.floor((now-checked)/60000)):null;
 // A status receipt alone does not establish a successful publication.
 const matching=valid(checked)&&valid(attempt)&&attempt>=checked-2000&&attempt-checked<=120000;
 const cloud=status?.status==="ok"&&matching&&rows>0;
 const state=status?.paused===true?"Collector paused":cloud?"Cloud refresh verified":"Cloud refresh not yet verified";
 return {state,age,attemptAt:valid(attempt)?new Date(attempt).toISOString():null,targetCount:Number.isInteger(targetCount)&&targetCount>=0&&targetCount<=335?targetCount:null,cloud};
}
