'use strict';
// Secondary existing queue routing only; absence of connected price is not a zero price.
function priceReview(a,b,price){
 const original=a.records.map(r=>({...r}));
 const names=new Map();for(const r of original){if(!names.has(r.mic))names.set(r.mic,new Set());names.get(r.mic).add(r.venue);}
 const grid=b.records.map(r=>({...r,venue:names.get(r.mic)?.size===1?[...names.get(r.mic)][0]:r.market,figi:null,priceStatus:r.priceStatus==='not_connected'?'missing':r.priceStatus}));
 const records=[...original,...grid];return price.build({generated:a.generated,summary:{listings:records.length,missingPrice:records.filter(r=>r.priceStatus==='missing').length},records});
}
module.exports={priceReview};
