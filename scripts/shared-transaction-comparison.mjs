// Offline transaction accounting comparison; no acquisition, publication or referral behavior.
function compareReportedAmounts(left,right){
  // Offline accounting arithmetic only; source authenticity and entity joins require review.
  const bases=new Set(["enterprise-value","equity-value","gross-consideration","net-proceeds","cash-consideration"]);
  function validate(r){
    if(!r||typeof r!=="object"||Array.isArray(r))throw Error("invalid_record");
    for(const k of ["transactionId","scopeId","entityId","documentId","section"])if(typeof r[k]!=="string"||!r[k].trim()||r[k].length>240)throw Error("invalid_"+k);
    if(!["buyer","seller"].includes(r.role))throw Error("invalid_role");
    if(r.basis!==null&&!bases.has(r.basis))throw Error("invalid_basis");
    if(r.currency!==null&&(typeof r.currency!=="string"||!/^[A-Z]{3}$/.test(r.currency)))throw Error("invalid_currency");
    if(r.minorUnits!==null&&(typeof r.minorUnits!=="string"||!/^(0|-?[1-9]\d{0,29})$/.test(r.minorUnits)))throw Error("invalid_amount");
    if(r.exponent!==null&&(!Number.isInteger(r.exponent)||r.exponent<0||r.exponent>4))throw Error("invalid_exponent");
    if(r.precisionMinorUnits!==null&&(typeof r.precisionMinorUnits!=="string"||!/^[1-9]\d{0,29}$/.test(r.precisionMinorUnits)))throw Error("invalid_precision");
    if(!["final","estimated","unknown"].includes(r.measurementStatus))throw Error("invalid_measurement_status");
    for(const k of ["measurementDate","publishedDate"]){
      const d=r[k];if(d===null&&k==="measurementDate")continue;
      if(typeof d!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(d)||!Number.isFinite(Date.parse(d+"T00:00:00Z"))||new Date(d+"T00:00:00Z").toISOString().slice(0,10)!==d)throw Error("invalid_"+k);
    }
    if(r.measurementDate!==null&&r.measurementStatus==="final"&&r.publishedDate<r.measurementDate)throw Error("invalid_date_order");
    // Lexical HTTPS reference check, not a network access or source-authorization check.
    if(typeof r.sourceUrl!=="string"||r.sourceUrl.length>2048||!/^https:\/\/[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:\/[^\s\\]*)?$/.test(r.sourceUrl))throw Error("invalid_source");
    const keys=["transactionId","scopeId","entityId","documentId","section","role","basis","currency","minorUnits","exponent","precisionMinorUnits","measurementStatus","measurementDate","publishedDate","sourceUrl"];
    return Object.fromEntries(keys.map(k=>[k,r[k]]));
  }
  const a=validate(left),b=validate(right),reasons=[];
  if(a.role===b.role||a.entityId===b.entityId)reasons.push("counterparty-identity");
  if(a.documentId===b.documentId||a.sourceUrl===b.sourceUrl)reasons.push("independent-document-required");
  for(const k of ["transactionId","scopeId","basis","currency","exponent","measurementDate","precisionMinorUnits"]){
    if(a[k]===null||b[k]===null)reasons.push("missing-"+k);
    else if(a[k]!==b[k])reasons.push("different-"+k);
  }
  if(a.minorUnits===null||b.minorUnits===null)reasons.push("missing-amount");
  if(a.measurementStatus!=="final"||b.measurementStatus!=="final")reasons.push("nonfinal-measurement");
  if(a.precisionMinorUnits!=="1"||b.precisionMinorUnits!=="1")reasons.push("exact-precision-required");
  return {schemaVersion:1,status:reasons.length?"not-comparable":"comparable-reported-amounts",reasons,left:a,right:b,differenceMinorUnits:reasons.length?null:(BigInt(a.minorUnits)-BigInt(b.minorUnits)).toString(),notice:"Arithmetic only; identity, accounting scope and source authenticity require independent review. No legal or misconduct conclusion."};
}

export {compareReportedAmounts};
