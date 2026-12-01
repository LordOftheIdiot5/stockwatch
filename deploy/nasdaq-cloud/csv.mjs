// Strict official Nasdaq minute CSV. No source rows retained.
const HEADER=["Trading date and time","Instrument identification code","Price","Missing Price","Price currency","Price notation","Quantity","Venue of execution","Trading system","Publication date and time","Venue of publication","Transaction identification code","Flags"];
const CCY={XSTO:"SEK",XCSE:"DKK",XHEL:"EUR"};
const NAME=/^NordicEquity-posttrade-(\d{4}-\d{2}-\d{2}T\d{4})(?:\.csv)?$/;
const AGE=48*3600000,DELAY=900000,MINUTE=60000;
const MAX=4*1024*1024;
const fmt=new Intl.DateTimeFormat("sv-SE",{timeZone:"Europe/Stockholm",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
export function localMinute(ms){const p=Object.fromEntries(fmt.formatToParts(ms).map(x=>[x.type,x.value]));return p.year+"-"+p.month+"-"+p.day+"T"+p.hour+p.minute;}
export function marketOpen(ms){const day=new Intl.DateTimeFormat("en-US",{timeZone:"Europe/Stockholm",weekday:"short"}).format(ms);const h=localMinute(ms).slice(-4);return !["Sat","Sun"].includes(day)&&h>="0900"&&h<="1830";}
function stamp(s){const m=/^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?Z$/.exec(s);if(!m)throw Error("timestamp");const base=Date.parse(m[1]+"Z");if(!Number.isFinite(base)||new Date(base).toISOString().slice(0,19)!==m[1])throw Error("timestamp");return BigInt(base)*1000n+BigInt((m[2]||"").padEnd(6,"0"));}
function amount(s){if(typeof s!=="string"||s.length>32||!/^\d+(?:\.\d+)?$/.test(s)||!(Number(s)>0&&Number(s)<=1e12))throw Error("amount");const [a,b=""]=s.split(".");return a.replace(/^0+(?=\d)/,"")+(b.replace(/0+$/,"")?"."+b.replace(/0+$/,""):"");}
export function csv(text){
 if(typeof text!=="string"||!text||text.length>MAX)throw Error("file size");
 text=text.replace(/^\uFEFF/,"");let fields=[],v="",quoted=false,closed=false,rows=[];
 function field(){fields.push(v);v="";closed=false}
 function line(){field();rows.push(fields);fields=[];if(rows.length>100002)throw Error("row limit")}
 for(let i=0;i<text.length;i++){
  const c=text[i];
  if(quoted){if(c==='"'){if(text[i+1]==='"'){v+='"';i++;}else{quoted=false;closed=true;}}else v+=c;continue;}
  if(c==='"'&&!closed&&!v){quoted=true;continue;}
  if(c===";"){field();continue;}
  if(c==="\r"||c==="\n"){if(c==="\r"&&text[i+1]==="\n")i++;line();continue;}
  if(closed||c==='"')throw Error("invalid CSV quote");
  v+=c;
 }
 if(quoted)throw Error("unterminated CSV");
 if(v||fields.length||closed)line();
 if(rows[0]?.length===1&&rows[0][0]==="sep=;")rows.shift();
 if(JSON.stringify(rows.shift())!==JSON.stringify(HEADER))throw Error("CSV header");
 if(rows.some(r=>r.length!==HEADER.length))throw Error("CSV width");
 return rows;
}
export function snapshot(files,records,now,{allowEmpty=false}={}){
 if(!Array.isArray(files)||files.length!==5||files.reduce((n,f)=>n+(typeof f?.text==="string"?f.text.length:MAX+1),0)>MAX)throw Error("batch bound");
 const target=new Map(records.map(r=>[r.isin+"|"+r.mic,r]));if(target.size!==records.length)throw Error("duplicate identity");
 const checked=BigInt(now)*1000n,delay=BigInt(DELAY)*1000n,age=BigInt(AGE)*1000n;
 const chosen=new Map(),blocked=new Set(),seen=new Map(),matched=new Set();let rows=0,invalid=0,lastMinute=null;
 for(const f of files){
  const m=NAME.exec(f.name);if(!m)throw Error("filename");
  const rr=csv(f.text);if(!rr.length)throw Error("empty report");
  const first=stamp(rr[0][9]),minute=Math.floor(Number(first/1000n)/MINUTE)*MINUTE;
  if(localMinute(minute)!==m[1]||minute+MINUTE+DELAY>now||now-minute>AGE|| (lastMinute!==null&&minute!==lastMinute+MINUTE))throw Error("report minute or gap");
  lastMinute=minute;
  for(const r of rr){
   rows++;if(rows>100000)throw Error("batch row limit");
   const [trade_s,isin,price,missing,ccy,notation,qty,mic,system,pub_s,pvenue,tid,flags]=r;
   const pub=stamp(pub_s);if(pub<BigInt(minute)*1000n||pub>=BigInt(minute+MINUTE)*1000n)throw Error("publication minute");
   const k=isin+"|"+mic,t=target.get(k);if(!t)continue;
   if(flags.split(",").some(x=>["CANC","AMND"].includes(x.trim()))){blocked.add(k);continue;}
   if(CCY[mic]!==ccy||t.currency!==ccy||pvenue!==mic||system!=="CLOB"||notation!=="MONE"||missing)continue;
   if(!["","---","ALGO"].includes(flags)){blocked.add(k);continue;}
   try{
    const trade=stamp(trade_s),p=amount(price),q=amount(qty);
    if(!(trade<=pub&&pub<=checked-delay&&checked-trade<=age)||!/^[A-Za-z0-9_.:-]{1,120}$/.test(tid))throw Error("invalid trade");
    matched.add(k);const id=k+"|"+tid,sig=[trade.toString(),pub.toString(),p,q].join("|");
    if(seen.has(id)){if(seen.get(id)!==sig)blocked.add(k);continue;}seen.set(id,sig);
    const old=chosen.get(k);
    if(!old||trade>old.trade)chosen.set(k,{trade,pub,p,price,trade_s,pub_s,conflict:false});
    else if(trade===old.trade){if(p!==old.p)old.conflict=true;else if(pub>old.pub){old.pub=pub;old.pub_s=pub_s;}}
   }catch{invalid++;blocked.add(k);}
  }
 }
 const out=[];
 for(const [k,v] of chosen){if(v.conflict)blocked.add(k);if(blocked.has(k))continue;out.push({...target.get(k),price:v.price,tradeTime:v.trade_s,publicationTime:v.pub_s});}
 if(!out.length&&!allowEmpty)throw Error("zero eligible observations");
 return {value:{schemaVersion:1,checkedAt:new Date(now).toISOString(),fileCount:files.length,firstFile:files[0].name,lastFile:files.at(-1).name,rows:out},withheld:[...blocked].map(k=>target.get(k)?.listingId).filter(Boolean),counts:{files:files.length,rows,matched:matched.size,published:out.length,invalid}};
}

// One latest observed trade per listing, never a price-history archive.
// A validated new batch can invalidate a previously retained listing. Gaps
// between sampled batches mean this is not a complete correction ledger.
export function mergeCurrent(previous,batch,records,now){
 const targets=new Map(records.map(r=>[r.listingId,r]));
 const blocked=new Set(batch.withheld);
 const latest=new Map();
 const checked=Date.parse(previous?.checkedAt);
 if(previous?.schemaVersion===1&&Number.isFinite(checked)&&checked<=now&&now-checked<=AGE&&
    Array.isArray(previous.rows)&&previous.rows.length<=335&&
    new Set(previous.rows.map(r=>r?.listingId)).size===previous.rows.length){
  for(const row of previous.rows){
   const t=targets.get(row?.listingId);
   if(!t||blocked.has(row.listingId)||Object.keys(t).some(k=>row[k]!==t[k]))continue;
   try{
    const trade=stamp(row.tradeTime),pub=stamp(row.publicationTime);
    amount(row.price);
    if(trade<=pub&&pub<=BigInt(checked-DELAY)*1000n&&BigInt(now)*1000n-trade<=BigInt(AGE)*1000n)
      latest.set(row.listingId,{...t,price:row.price,tradeTime:row.tradeTime,publicationTime:row.publicationTime});
   }catch{}
  }
 }
 for(const r of batch.value.rows){
  const old=latest.get(r.listingId);
  if(!old||stamp(r.tradeTime)>stamp(old.tradeTime)){latest.set(r.listingId,r);continue;}
  if(stamp(r.tradeTime)===stamp(old.tradeTime)){
   if(amount(r.price)!==amount(old.price)){latest.delete(r.listingId);continue;}
   if(stamp(r.publicationTime)>stamp(old.publicationTime))latest.set(r.listingId,r);
  }
 }
 return {...batch.value,rows:[...latest.values()].sort((a,b)=>a.listingId.localeCompare(b.listingId))};
}
