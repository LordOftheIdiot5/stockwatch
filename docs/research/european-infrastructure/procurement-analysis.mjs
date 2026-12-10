function analyzeProcurement(p){
 const check=(x,m)=>{if(!x)throw Error(m)},fam=c=>["31170000","31171000","31172000","31173000","31174000","31213200"].includes(c)?"transformers":c==="31151000"?"converters":c==="31214000"?"switchgear":["31321300","31321500"].includes(c)?"cables":null;
 const count=(o,k)=>o[k]=(o[k]??0)+1;const type={},country={},families={},ids=new Set(),notices=[];
 check(p.schemaVersion===1&&p.truncated===false&&p.rows.length===p.reviewedNotices&&p.returnedNotices===p.totalMatchingNotices&&p.returnedNotices===p.reviewedNotices+p.excludedUnverifiedCpv,"counts");
 for(const n of [...p.rows].sort((a,b)=>a.publicationNumber.localeCompare(b.publicationNumber))){
  check(/^\d+-\d{4}$/.test(n.publicationNumber)&&!ids.has(n.publicationNumber),"duplicate or invalid notice");ids.add(n.publicationNumber);
  check(/^\d{4}-\d{2}-\d{2}$/.test(n.publicationDate)&&Number.isFinite(Date.parse(n.publicationDate))&&new Date(n.publicationDate).toISOString().slice(0,10)===n.publicationDate&&n.publicationDate>=p.windowStart&&n.publicationDate<=p.windowEnd,"date");
  check(["cn-standard","can-standard"].includes(n.noticeType),"type");
  check(n.source===`https://ted.europa.eu/en/notice/-/detail/${n.publicationNumber}`,"url");
  check(Array.isArray(n.matchedCpv)&&n.matchedCpv.length&&new Set(n.matchedCpv).size===n.matchedCpv.length&&n.matchedCpv.every(c=>Object.hasOwn(p.codes,c)&&fam(c)),"cpv");
  check(Array.isArray(n.buyerCountries)&&n.buyerCountries.length===1&&/^[A-Z]{3}$/.test(n.buyerCountries[0]),"country");
  const c=n.buyerCountries[0],fs=[...new Set(n.matchedCpv.map(fam))].sort();count(type,n.noticeType);count(country,c);
  for(const k of fs){const x=families[k]??={count:0,types:{},countries:{}};x.count++;count(x.types,n.noticeType);count(x.countries,c)}
  notices.push({id:n.publicationNumber,date:n.publicationDate,type:n.noticeType,country:c,cpv:n.matchedCpv,families:fs,source:n.source});
 }
 return {windowStart:p.windowStart,windowEnd:p.windowEnd,reviewed:ids.size,type,country,families,multiFamily:notices.filter(n=>n.families.length>1).length,notices};
}
export {analyzeProcurement};
