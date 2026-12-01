// Runtime minimal projection from the existing private, integrity-checked reference receipt.
// The public display never returns the receipt, source rows, FIGIs or LEIs.
export const RECEIPT="listing-identity/v1/receipts/2084f673e73013d83072b45b0337afc2f1439524a2b77d4af2f418d6b81b3228.json";
export const POINTER="listing-identity/v1/current/nordic.json";
const CCY={XSTO:"SEK",XHEL:"EUR",XCSE:"DKK"};
const MAX=1024*1024;
const sha=async raw=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",raw)),b=>b.toString(16).padStart(2,"0")).join("");
const decode=raw=>JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(raw));
const validISIN=s=>{
 if(typeof s!=="string"||!/^[A-Z]{2}[A-Z0-9]{9}[0-9]$/.test(s))return false;
 const d=[...s].map(c=>c>="A"?String(c.charCodeAt(0)-55):c).join("");
 return [...d].reverse().reduce((n,c,i)=>{const a=Number(c)*(i%2?2:1);return n+(a>9?a-9:a)},0)%10===0;
};
async function read(bucket,key,hash){
 const obj=await bucket.get(key);
 if(!obj||!Number.isInteger(obj.size)||obj.size<1||obj.size>MAX)throw Error("reference unavailable");
 const raw=await obj.arrayBuffer();
 if(raw.byteLength!==obj.size||await sha(raw)!==hash)throw Error("reference integrity");
 return decode(raw);
}
export function project(doc,fixed,inventory,targets,expansion){
 if(doc.schemaVersion!==1||doc.group!=="nordic"||doc.currentStateEstablished!==false||doc.publicPublication!==false||
    doc.source!=="ESMA FIRDS"||!Array.isArray(doc.records)||doc.candidateMatches!==doc.records.length||
    doc.records.length>335)throw Error("reference scope");
 const known=new Map(inventory.map(r=>[r.id,r]));
 const symbols=new Map([...targets.map(r=>["ref:"+r.id,r.symbol]),...expansion.map(r=>["registry:"+r.mic+":"+r.figi,r.ticker])]);
 const out=new Map(fixed.map(r=>[r.listingId,r]));
 const pairs=new Map(fixed.map(r=>[r.isin+"|"+r.mic,r.listingId]));
 if(out.size!==fixed.length||pairs.size!==fixed.length||known.size!==inventory.length)throw Error("duplicate base");
 const seen=new Set();
 for(const r of doc.records){
  const k=r.isin+"|"+r.mic;
  if(seen.has(r.listingId)||!validISIN(r.isin)||!Object.hasOwn(CCY,r.mic)||
     r.status!=="exact_candidate_join"||r.reviewRequired!==true||r.pricePublicationAllowed!==false)throw Error("invalid candidate");
  seen.add(r.listingId);
  const old=known.get(r.listingId),symbol=symbols.get(r.listingId);
  if(!old||old.mic!==r.mic||old.figi!==r.figi)continue;
  if(old.isin&&old.isin!==r.isin)throw Error("inventory ISIN conflict");
  if(r.currency!==CCY[r.mic]||typeof symbol!=="string"||!symbol.trim()||symbol.length>40)continue;
  const item={listingId:r.listingId,symbol,isin:r.isin,mic:r.mic,currency:r.currency};
  if(out.has(r.listingId)){
   if(Object.keys(item).some(k=>out.get(r.listingId)[k]!==item[k]))throw Error("fixed conflict");
  }
  if(pairs.has(k)&&pairs.get(k)!==r.listingId)throw Error("pair conflict");
  out.set(r.listingId,item);pairs.set(k,r.listingId);
 }
 return [...out.values()].sort((a,b)=>a.listingId.localeCompare(b.listingId));
}
async function pointerKey(bucket){
 const obj=await bucket.get(POINTER);
 if(!obj||!Number.isInteger(obj.size)||obj.size<1||obj.size>4096)throw Error("pointer unavailable");
 const raw=await obj.arrayBuffer();
 if(raw.byteLength!==obj.size)throw Error("pointer size");
 const p=decode(raw);
 if(p.schemaVersion!==1||p.group!=="nordic"||!/^listing-identity\/v1\/receipts\/[a-f0-9]{64}\.json$/.test(p.receiptKey))
   throw Error("pointer scope");
 return p.receiptKey;
}
async function fromReceipt(bucket,key,fixed,inventory,targets,expansion,now){
 const receipt=await read(bucket,key,key.split("/").at(-1).slice(0,-5));
 const digest=receipt.objectSha256,date=receipt.sourceDate;
 if(receipt.schemaVersion!==1||receipt.currentStateEstablished!==false||receipt.publicPublication!==false||
    receipt.readbackVerified!==true||!/^\d{4}-\d{2}-\d{2}$/.test(date)||!/^[a-f0-9]{64}$/.test(digest)||
    receipt.objectKey!=="listing-identity/v1/nordic/"+date+"/"+digest+".json")throw Error("receipt scope");
 const baseline=Date.parse(date+"T00:00:00Z"),observed=Date.parse(receipt.mappingObservedAt);
 if(!Number.isFinite(baseline)||!Number.isFinite(observed)||baseline<Date.parse("2026-11-28T00:00:00Z")||
    observed<baseline||observed>now||now-baseline>14*86400000)throw Error("stale reference");
 const doc=await read(bucket,receipt.objectKey,digest);
 if(doc.sourceDate!==date||doc.candidateMatches!==receipt.candidateMatches)throw Error("receipt mismatch");
 const records=project(doc,fixed,inventory,targets,expansion);
 return {records,status:"verified_reference_projection"};
}
export async function expandedTargets(bucket,fixed,inventory,targets,expansion,now){
 let key;
 try{key=await pointerKey(bucket);}catch{}
 for(const k of [...new Set([key,RECEIPT].filter(Boolean))]){
  try{return await fromReceipt(bucket,k,fixed,inventory,targets,expansion,now);}catch{}
 }
 return {records:fixed,status:"fixed_only_reference_unavailable"};
}

export function coverageCounts(inventory,observations){
 const ids=new Map(inventory.map(r=>[r.id,r]));
 if(ids.size!==inventory.length)throw Error("duplicate baseline listing");
 const baseline=new Set(inventory.filter(r=>typeof r.priceDate==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(r.priceDate)).map(r=>r.id));
 const current=new Set(observations.filter(r=>ids.has(r.listingId)).map(r=>r.listingId));
 const additional=[...current].filter(id=>!baseline.has(id)).length;
 return {universe:ids.size,baselineDated:baseline.size,currentNasdaq:current.size,additional,combined:baseline.size+additional};
}
