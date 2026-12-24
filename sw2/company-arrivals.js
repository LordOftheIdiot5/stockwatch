// The optional dates belong to the exact public projection shown on this page.
export function arrivals(d,now=Date.now()){
  const h=d.history,r=d.onboard;
  if(!h?.addedAt||h.schema!==1||!r?.signed||h.generation!==r.generation||
     h.payloadHash!==r.payloadHash||d.issuersV1?.payloadHash!==r.payloadHash||
     d.issuersV1.generation!==r.generation)return null;
  const result=new Map();
  for(const row of d.issuersV1.companies){
    const at=h.addedAt[row.id];
    if(typeof at!=='string'||!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(at))continue;
    const time=Date.parse(at);
    if(time<=now&&now-time<30*86400000)result.set(row.id,time);
  }
  return result;
}
