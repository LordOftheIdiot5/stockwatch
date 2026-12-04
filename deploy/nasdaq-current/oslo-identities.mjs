// Same reviewed exchange overlay as the collection path; never change legacy IDs.
export function reviewedOslo(rows,doc){
 if(doc?.schemaVersion!==1||!Array.isArray(doc.records))throw Error("Oslo identity schema");
 const known=new Map(rows.map(r=>[r.id,r])),changes=new Map(),pairs=new Map(rows.filter(r=>r.isin&&r.mic).map(r=>[r.isin+"|"+r.mic,r.id]));
 if(known.size!==rows.length)throw Error("duplicate inventory");
 for(const v of doc.records){
  const r=known.get(v.listingId);
  if(!r||changes.has(r.id)||r.id!=="registry:XOSL:"+v.registryFigi||r.figi!==v.registryFigi||r.name!==v.registryName||r.mic!==v.registryMic||v.registryMic!=="XOSL"||!["XOSL","MERK","XOAS"].includes(v.mic)||!/^NO[0-9]{10}$/.test(v.isin)||v.currency!=="NOK"||!v.source.startsWith("https://live.euronext.com/")||v.identityStatus!=="reviewed_exchange_issuer_match"||(r.isin&&r.isin!==v.isin))throw Error("Oslo identity mismatch");
  const pair=v.isin+"|"+v.mic;if(pairs.has(pair)&&pairs.get(pair)!==r.id)throw Error("duplicate exchange pair");
  pairs.set(pair,r.id);changes.set(r.id,{...r,mic:v.mic,isin:v.isin,registryMic:r.mic,sourceIdentity:v.source});
 }
 return rows.map(r=>changes.get(r.id)||r);
}
