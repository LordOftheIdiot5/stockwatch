function anomalies(p,t,asOf){
 const day=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
 const q=s=>typeof s==="string"&&/^\d{4}-Q[1-4]$/.test(s);
 const end=s=>s.slice(0,4)+"-"+["03-31","06-30","09-30","12-31"][Number(s.slice(-1))-1];
 const prior=(s,n)=>`${Number(s.slice(0,4))-n}${s.slice(4)}`;
 const median=a=>{const b=[...a].sort((x,y)=>x-y),i=Math.floor(b.length/2);return b.length%2?b[i]:(b[i-1]+b[i])/2};
 if(!day(asOf)||p.schemaVersion!==1||p.dataset!=="sts_cobp_q"||p.publication!=="public_statistical_projection"||!day(p.retrievedAt?.slice(0,10))||p.retrievedAt.slice(0,10)>asOf||!day(t.asOf)||t.asOf>asOf||t.publicationAuthorized!==false||t.executionAuthorized!==false)throw Error("invalid availability/scope");
 const policy={baselineYoYs:8,minAbsoluteDeviationPP:20,robustZThreshold:3.5,minMADpp:2,allowedFlag:""};
 const findings=[],screen=[],transportCoverage=[],seen=new Set();
 for(const s of p.series){
 if(Object.keys(s).some(k=>!["geo","observations"].includes(k))||!/^[A-Z]{2}$/.test(s.geo)||seen.has(s.geo))throw Error("duplicate geography");seen.add(s.geo);
 const m=new Map();for(const row of s.observations){const [period,value,flag]=row;if(!q(period)||m.has(period)||!Number.isFinite(value)||value<0||typeof flag!=="string"||end(period)>p.retrievedAt.slice(0,10))throw Error("invalid series row");m.set(period,{period,value,flag})}
 const latest=[...m.keys()].sort().at(-1);if(!latest){screen.push({geo:s.geo,disposition:"empty"});continue}
 const base={geo:s.geo,period:latest,flag:m.get(latest).flag,latestIndex:m.get(latest).value};
 const points=Array.from({length:policy.baselineYoYs+2},(_,i)=>m.get(prior(latest,i)));
 if(points.some(x=>!x||x.value<=0)){screen.push({...base,disposition:"insufficient_contiguous_same_season_history"});continue}
 if(points.some(x=>x.flag!==policy.allowedFlag)){screen.push({...base,disposition:"source_flags_held",flags:[...new Set(points.map(x=>x.flag))].sort()});continue}
 const growth=points.slice(0,-1).map((x,i)=>(x.value/points[i+1].value-1)*100),current=growth[0],history=growth.slice(1),med=median(history),mad=median(history.map(x=>Math.abs(x-med))),delta=current-med;
 if(mad<policy.minMADpp){screen.push({...base,disposition:"low_dispersion_held",mad});continue}
 const z=0.67448975*delta/mad,trigger=Math.abs(delta)>=policy.minAbsoluteDeviationPP&&Math.abs(z)>=policy.robustZThreshold;
 const row={...base,disposition:trigger?"threshold_crossing":"screened_no_crossing",yoyPct:current,baselineMedianYoYPct:med,madPP:mad,deviationPP:delta,robustZ:z,baselineN:history.length};
 screen.push(row);
 if(trigger)findings.push({id:`D03-v1|housing_permits|${s.geo}|${latest}`,rule:"same_season_robust_deviation",subject:s.geo,period:latest,metrics:{index:base.latestIndex,yoyPct:current,baselineMedianYoYPct:med,madPP:mad,deviationPP:delta,robustZ:z,baselineN:history.length},evidence:points.map(x=>({dataset:"permits",id:`${s.geo}|${x.period}`,value:x.value,flag:x.flag})),sourceUrls:[p.sourceDataBrowser],knownFrom:p.retrievedAt.slice(0,10),classification:"historical_snapshot_research_lead",limitations:["Latest retained revised snapshot, not vintage backtest. Unadjusted permits index; same-quarter year-on-year comparison. Permits are not construction starts, completions, spending or company revenue. Eight baseline observations and exploratory threshold, not statistical significance."],publicationAuthorized:false,executionAuthorized:false});
 }
 const groups=new Map();for(const x of t.observations){if(x.status!=="observed"||x.publicationAuthorized!==false)continue;const k=[x.source,x.scope,x.metric,x.unit,x.periodFrequency].join("|");if(!groups.has(k))groups.set(k,[]);groups.get(k).push(x)}
 for(const [key,rows] of groups){const latest=rows.map(x=>x.period).sort().at(-1),periods=new Set(rows.map(x=>x.period));if(periods.size!==rows.length)throw Error("duplicate transport period");const count=Array.from({length:10},(_,i)=>periods.has(prior(latest,i))).filter(Boolean).length;transportCoverage.push({key,latest,observations:rows.length,sameSeasonPoints:count,required:10,disposition:count<10?"insufficient_same_season_history":"adapter_review_required"})}
 return {schemaVersion:1,version:"D03-v1",asOf,policy,screen:screen.sort((a,b)=>a.geo.localeCompare(b.geo)),findings:findings.sort((a,b)=>a.id.localeCompare(b.id)),transportCoverage:transportCoverage.sort((a,b)=>a.key.localeCompare(b.key)),publicationAuthorized:false,executionAuthorized:false};
}
module.exports={anomalies};
