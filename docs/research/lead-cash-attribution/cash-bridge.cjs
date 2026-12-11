'use strict';
// Research-only, caller-authenticated reviewed input required.
function cashBridge(input,review){
 const fail=m=>{throw Error(m)};
 const isDate=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
 const isInt=Number.isSafeInteger;
 const safe=n=>{if(!isInt(n))fail("unsafe arithmetic");return n};
 if(!input||!review||review.reviewed!==true||review.classification!=="descriptive_research_only"||review.publicationAuthorized!==false||review.executionAuthorized!==false)fail("review scope");
 if(typeof review.entity!=="string"||!review.entity.trim()||typeof review.scope!=="string"||!review.scope.trim()||review.basis!=="indirect_operating_cash_flow"||!["EUR","USD","GBP","NOK","SEK","DKK"].includes(review.currency)||![1,1000,1000000].includes(review.scale))fail("definition");
 if(!isDate(input.asOf)||!isDate(review.knownFrom)||!isDate(review.cutoff)||input.asOf>review.cutoff||review.knownFrom>review.cutoff||review.knownFrom>input.asOf)fail("cutoff");
 if(!input.source||input.source.url!==review.sourceUrl||!/^https:\/\/[^/\s]+\/\S+$/.test(review.sourceUrl)||input.source.currency!==review.sourceUnit||typeof input.source.locator!=="string"||!input.source.locator||input.publicationAuthorized!==false||input.executionAuthorized!==false)fail("source scope");
 const parse=p=>{if(typeof p!=="string")fail("period");const a=p.split("/");if(a.length!==2||!a.every(isDate)||a[0]>a[1]||a[0].slice(0,4)!==a[1].slice(0,4))fail("period");return a};
 if(!Array.isArray(input.source.periods)||input.source.periods.length!==2)fail("period count");
 const [a,b]=input.source.periods.map(parse);
 if(b[0].slice(0,4)<=a[0].slice(0,4)||a.some((v,i)=>v.slice(5)!==b[i].slice(5))||b[1]>review.knownFrom)fail("period compatibility");
 const allowed=["profit","noncash_adjustments","tax_payments","noncurrent_balance_changes","receivables","inventory","other_current_assets","current_liabilities"];
 if(!Array.isArray(review.lineMap)||!review.lineMap.length||review.lineMap.length>200||!Array.isArray(input.lines)||input.lines.length!==review.lineMap.length)fail("line coverage");
 const map=new Map();for(const x of review.lineMap){if(!x||typeof x.metric!=="string"||!x.metric.trim()||map.has(x.metric)||!allowed.includes(x.group))fail("line mapping");map.set(x.metric,x.group)}
 if([...map.values()].filter(v=>v==="profit").length!==1)fail("profit anchor");
 if(!Array.isArray(input.reportedOCF)||input.reportedOCF.length!==2||!input.reportedOCF.every(isInt)||!isInt(review.maxResidual)||review.maxResidual<0||review.maxResidual>2)fail("total/tolerance");
 const seen=new Set(),lines=[];let priorSum=0,currentSum=0;const groups=new Map();
 for(const x of input.lines){if(!x||!map.has(x.metric)||seen.has(x.metric)||!isInt(x.prior)||!isInt(x.current))fail("invalid or duplicate line");seen.add(x.metric);const delta=safe(x.current-x.prior);if(Object.hasOwn(x,"delta")&&x.delta!==delta)fail("stale delta");priorSum=safe(priorSum+x.prior);currentSum=safe(currentSum+x.current);const group=map.get(x.metric);lines.push({metric:x.metric,group,prior:x.prior,current:x.current,delta});const v=groups.get(group)??{group,prior:0,current:0,delta:0};v.prior=safe(v.prior+x.prior);v.current=safe(v.current+x.current);v.delta=safe(v.delta+delta);groups.set(group,v)}
 const [prior,current]=input.reportedOCF,residual=[safe(prior-priorSum),safe(current-currentSum)];if(residual.some(x=>Math.abs(x)>review.maxResidual))fail("unreconciled statement");
 const delta=safe(current-prior),residualDelta=safe(residual[1]-residual[0]);const net=safe(lines.reduce((s,x)=>safe(s+x.delta),0)+residualDelta);if(net!==delta)fail("bridge mismatch");
 const adverse=lines.filter(x=>x.delta<0).sort((a,b)=>a.delta-b.delta||a.metric.localeCompare(b.metric)),favorable=lines.filter(x=>x.delta>0).sort((a,b)=>b.delta-a.delta||a.metric.localeCompare(b.metric));
 const negative=safe(adverse.reduce((s,x)=>safe(s+x.delta),0)+Math.min(0,residualDelta)),positive=safe(favorable.reduce((s,x)=>safe(s+x.delta),0)+Math.max(0,residualDelta));
 const profit=lines.find(x=>x.group==="profit");
 const capex=input.capexPayments===undefined?null:input.capexPayments;
 if(capex!==null&&(!Array.isArray(capex)||capex.length!==2||!capex.every(x=>isInt(x)&&x>=0)))fail("capex cash payment");
 return {schemaVersion:1,entity:review.entity,scope:review.scope,source:{url:input.source.url,locator:input.source.locator,knownFrom:review.knownFrom,periods:input.source.periods},currency:review.currency,scale:review.scale,prior,current,delta,changePct:prior>0?100*delta/prior:null,profitDelta:profit.delta,profitCashDivergence:profit.delta>0&&delta<0,groups:[...groups.values()].sort((a,b)=>a.group.localeCompare(b.group)),adverse,favorable,grossAdverse:negative,grossFavorable:positive,residual,residualDelta,largestAdverseShareOfGrossAdverse:negative<0&&adverse.length?100*adverse[0].delta/negative:null,cashAfterCapex:capex===null?null:[safe(prior-capex[0]),safe(current-capex[1])],cashAfterCapexDefinition:capex===null?null:"Operating cash flow less separately reported intangible/PPE cash payments; not issuer-defined free cash flow.",classification:"descriptive_research_only",publicationAuthorized:false,executionAuthorized:false,limitations:["Caller must independently authenticate statement bytes, entity, scope, period, reviewed line mapping and rights. This pure function is not a trust boundary.","Accounting changes are not causal explanations or forecasts. No inference of tax timing, inventory intent or recurring cash flows from category labels.","Residual is preserved separately; tolerance is reviewed per statement and limited to two reported units. Percent change suppressed when prior cash flow is nonpositive."]};
}
module.exports={cashBridge};
