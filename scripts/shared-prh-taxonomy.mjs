// Offline PRH reporting-guidance registry. No taxonomy downloads or fact approval.
function prhSbrExpectation({periodStart,scope,companyForm,listed,accountingStandard,observedSchemaRef}={}){
 const source="https://www.prh.fi/en/companiesandorganisations/financial_statements/digital-financial-reporting/taxonomies/applicable-taxonomy-versions.html";
 const blocked=reason=>({schemaVersion:1,status:"unsupported",reason,source,financialFactsApproved:false});
 if(typeof periodStart!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(periodStart)||!Number.isFinite(Date.parse(periodStart+"T00:00:00Z"))||new Date(periodStart+"T00:00:00Z").toISOString().slice(0,10)!==periodStart)return blocked("invalid-period-start");
 if(!["limited-company","public-limited-company"].includes(companyForm)||typeof listed!=="boolean"||(companyForm==="limited-company"&&listed))return blocked("unverified-company-form");
 if(!["individual","consolidated"].includes(scope))return blocked("unknown-scope");
 if(accountingStandard!=="FAS")return blocked("outside-FAS-pilot");
 if(listed&&scope==="consolidated")return blocked("listed-consolidated-ESEF-required");
 const year=Number(periodStart.slice(0,4));if(year<2024||year>2026)return blocked("period-outside-reviewed-guidance");
 const version=year===2026?"SBR-DPM-2025-12-31_fix_2026-02-19":"SBR-DPM-2022-09-30";
 const pathDate=year===2026?"2025-10-16":"2022-09-30";
 const expectedSchemaRef="http://www.valtiokonttori.fi/fi/fr/xbrl/crr/fws/oytp/kpl-2016-12/"+pathDate+"/mod/oytp_gaap_"+(scope==="individual"?"ind":"con")+".xsd";
 const status=observedSchemaRef==null?"expectation-only":observedSchemaRef===expectedSchemaRef?"entry-point-match":"entry-point-mismatch";
 return {schemaVersion:1,status,source,sourceUpdated:"2026-09-17",periodStart,scope,companyForm,listed,accountingStandard,version,expectedSchemaRef,observedSchemaRef:typeof observedSchemaRef==="string"&&observedSchemaRef.length<=2048?observedSchemaRef:null,packageVerified:false,financialFactsApproved:false,notice:"Guidance match only; does not validate taxonomy bytes, identity, namespaces, dimensions, concepts, filing or accounting values. Never dereference the schema reference automatically."};
}

export {prhSbrExpectation};
