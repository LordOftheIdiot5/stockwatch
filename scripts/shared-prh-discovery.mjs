// Offline discovery metadata only; no acquisition, publication or financial fact mapping.
function normalizePrhRegistrationPage(raw,{start,end,page=1}={}){
 const day=x=>typeof x==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(x)&&Number.isFinite(Date.parse(x+"T00:00:00Z"))&&new Date(x+"T00:00:00Z").toISOString().slice(0,10)===x;
 if(!day(start)||!day(end)||start>end||!Number.isInteger(page)||page<1||page>100000)throw Error("invalid_query");
 if(typeof raw!=="string"||raw.length>2000000)throw Error("invalid_payload");
 const d=JSON.parse(raw);
 if(!d||!Number.isSafeInteger(d.totalResults)||d.totalResults<0||!Array.isArray(d.financials)||d.financials.length>10000||d.financials.length>d.totalResults)throw Error("invalid_page");
 const seen=new Set(),entries=[];
 for(const row of d.financials){
   if(!row||typeof row.businessId!=="string"||!/^\d{7}-\d$/.test(row.businessId)||row.businessId==="0000000-0")throw Error("invalid_business_id");
   const rem=[7,9,10,5,8,4,2].reduce((s,w,i)=>s+w*Number(row.businessId[i]),0)%11;
   if(rem===1||Number(row.businessId[8])!==(11-rem)%11)throw Error("invalid_checksum");
   if(!day(row.financialDate)||!day(row.registrationDate)||row.registrationDate<start||row.registrationDate>end||row.financialDate>row.registrationDate)throw Error("invalid_dates");
   const key=[row.businessId,row.financialDate,row.registrationDate].join("|");if(seen.has(key))throw Error("duplicate_registration");seen.add(key);
   entries.push({businessId:row.businessId,financialDate:row.financialDate,registrationDate:row.registrationDate});
 }
 entries.sort((a,b)=>a.businessId.localeCompare(b.businessId)||a.financialDate.localeCompare(b.financialDate)||a.registrationDate.localeCompare(b.registrationDate));
 return {schemaVersion:1,source:"PRH open data",query:{start,end,page},reportedTotal:d.totalResults,entryCount:entries.length,entries,notice:"Discovery metadata only. Business form, identity, filing bytes, revisions, accounting facts and source rights require separate validation before individual record publication."};
}

export {normalizePrhRegistrationPage};
