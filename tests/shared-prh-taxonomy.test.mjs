import test from 'node:test';
import assert from 'node:assert/strict';
import {prhSbrExpectation} from '../scripts/shared-prh-taxonomy.mjs';

function tests(assert,fn){
 const base={periodStart:"2025-01-01",scope:"individual",companyForm:"limited-company",listed:false,accountingStandard:"FAS"};
 const run=(v={})=>fn({...base,...v});
 return [
 ["2024 and 2025 retain the earlier package",()=>{assert.equal(run().version,"SBR-DPM-2022-09-30");assert.equal(run({periodStart:"2024-12-31"}).version,"SBR-DPM-2022-09-30")}],
 ["2026 version and entry point date are distinct",()=>{const x=run({periodStart:"2026-01-01"});assert.equal(x.version,"SBR-DPM-2025-12-31_fix_2026-02-19");assert.equal(x.expectedSchemaRef.includes("/2025-10-16/"),true)}],
 ["individual and consolidated entry points differ",()=>{assert.equal(run().expectedSchemaRef.endsWith("oytp_gaap_ind.xsd"),true);assert.equal(run({scope:"consolidated"}).expectedSchemaRef.endsWith("oytp_gaap_con.xsd"),true)}],
 ["exact entry point accepted as guidance match only",()=>{const x=run({observedSchemaRef:run().expectedSchemaRef});assert.equal(x.status,"entry-point-match");assert.equal(x.packageVerified,false);assert.equal(x.financialFactsApproved,false)}],
 ["different scheme and suffix are not accepted",()=>{assert.equal(run({observedSchemaRef:run().expectedSchemaRef.replace("http:","https:")}).status,"entry-point-mismatch");assert.equal(run({observedSchemaRef:run({scope:"consolidated"}).expectedSchemaRef}).status,"entry-point-mismatch")}],
 ["listed consolidated requires different taxonomy",()=>assert.equal(run({companyForm:"public-limited-company",listed:true,scope:"consolidated"}).reason,"listed-consolidated-ESEF-required")],
 ["listed individual is within documented FAS scope",()=>assert.equal(run({companyForm:"public-limited-company",listed:true}).status,"expectation-only")],
 ["unverified company forms and listing status fail closed",()=>{assert.equal(run({companyForm:"bank"}).status,"unsupported");assert.equal(run({listed:null}).status,"unsupported")}],
 ["IFRS never implicitly maps to FAS",()=>assert.equal(run({accountingStandard:"IFRS"}).reason,"outside-FAS-pilot")],
 ["unsupported years and invalid calendar dates rejected",()=>{assert.equal(run({periodStart:"2027-01-01"}).status,"unsupported");assert.equal(run({periodStart:"2026-02-30"}).status,"unsupported")}],
 ["unknown scope fails closed",()=>assert.equal(run({scope:null}).reason,"unknown-scope")]
 ];
}

for(const [name,run] of tests(assert,prhSbrExpectation))test(name,run);
