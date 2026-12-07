/* Calendar alignment for source-dated research series. No interpolation. */
const dayMs=86400000;
export function period(raw,frequency=""){
 if(typeof raw!=="string")return null;
 const m=/^(\d{4})(?:(?:-?Q([1-4]))|(?:[-M](\d{2})(?:-(\d{2}))?))?$/.exec(raw);if(!m)return null;
 const y=+m[1],q=+m[2],mo=+m[3],d=+m[4];if(y<1900||y>2100||m[3]&&(mo<1||mo>12))return null;
 if(m[4]){const t=Date.UTC(y,mo-1,d);if(d<1||new Date(t).getUTCDate()!==d||new Date(t).getUTCMonth()!==mo-1)return null;}
 let kind=q?"quarterly":!mo?"annual":!d?"monthly":"daily";
 if(["annual","quarterly","monthly"].includes(frequency)){if(frequency==="quarterly"&&!q&&!mo||frequency==="monthly"&&!mo)return null;kind=frequency;}
 if(frequency==="weekly"&&d)kind="weekly";
 if(frequency==="business_day"&&d)kind="business_day";
 if(kind==="annual")return {key:String(y),n:y,kind};
 if(kind==="quarterly"){const quarter=q||Math.ceil(mo/3);return {key:y+"-Q"+quarter,n:y*4+quarter-1,kind};}
 if(kind==="monthly")return {key:y+"-"+String(mo).padStart(2,"0"),n:y*12+mo-1,kind};
 const n=Date.UTC(y,mo-1,d)/dayMs;return {key:new Date(n*dayMs).toISOString().slice(0,10),n,kind};
}
function label(n,kind){
 if(kind==="annual")return String(n);
 if(kind==="quarterly")return Math.floor(n/4)+"-Q"+(n%4+1);
 if(kind==="monthly")return Math.floor(n/12)+"-"+String(n%12+1).padStart(2,"0");
 return new Date(n*dayMs).toISOString().slice(0,10);
}
export function normalized(history,frequency=""){
 const values=new Map(),types=new Set();
 for(const r of Array.isArray(history)?history:[]){if(!r)continue;const p=period(Array.isArray(r)?r[0]:r.date||r.period||r.periodEnd,frequency),v=Array.isArray(r)?r[1]:r.value;if(!p||typeof v!=="number"||!Number.isFinite(v))continue;types.add(p.kind);if(values.has(p.n)&&values.get(p.n)!==v)values.set(p.n,null);else if(!values.has(p.n))values.set(p.n,v);}
 if(types.size!==1)return {kind:null,points:[],values:new Map()};
 const kind=[...types][0],points=[...values].filter(([,v])=>v!==null).sort((a,b)=>a[0]-b[0]).map(([n,v])=>[label(n,kind),v]);
 return {kind,points,values};
}
export function aligned(series,years=0,{indexed=false}={}){
 const h=series.map(s=>normalized(s.history,s.frequency));
 if(!h.length||h.some(x=>!x.kind||!x.points.length)||h.some(x=>x.kind!==h[0].kind))return {error:"No compatible source periods."};
 const kind=h[0].kind;
 if(series.length>1&&series.some(s=>s.unit!==series[0].unit))return {error:"Different source units; select a comparable measure."};
 const all=h.flatMap(x=>[...x.values.keys()]),last=Math.max(...all);let cut=Math.min(...all);
 if(years){if(kind==="annual")cut=Math.max(cut,last-years);else if(kind==="quarterly")cut=Math.max(cut,last-years*4);else if(kind==="monthly")cut=Math.max(cut,last-years*12);else{const d=new Date(last*dayMs);d.setUTCFullYear(d.getUTCFullYear()-years);cut=Math.max(cut,+d/dayMs);}}
 const step=kind==="weekly"?7:1;
 if(kind==="weekly"&&all.some(n=>(n-last)%7!==0))return {error:"Weekly series use different reporting weekdays."};
 if(step===7)cut=last-Math.floor((last-cut)/7)*7;
 if(last-cut>20000*step)return {error:"Requested calendar window exceeds supported size."};
 let ns=[];for(let n=cut;n<=last;n+=step){if(kind==="business_day"&&[0,6].includes(new Date(n*dayMs).getUTCDay())&&!h.some(x=>x.values.has(n)))continue;ns.push(n);}
 let base=null;if(indexed&&h.length>1){base=ns.find(n=>h.every(x=>typeof x.values.get(n)==="number"&&x.values.get(n)>0));if(base===undefined)return {error:"No shared positive observation period."};ns=ns.filter(n=>n>=base);}
 if(!ns.length)return {error:"No observations in selected window."};
 return {labels:ns.map(n=>label(n,kind)),values:h.map(x=>ns.map(n=>{const v=x.values.get(n);return typeof v==="number"?(base===null?v:100*v/x.values.get(base)):null;})),base:base===null?null:label(base,kind),kind};
}
