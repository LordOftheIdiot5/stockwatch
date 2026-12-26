import test from 'node:test';
import assert from 'node:assert/strict';
import {compareAnnualOperatingPerformance} from '../scripts/shared-annual-performance.mjs';

function checks(assert,compare){
 const account=(year,revenue="100.00",profit="10.00")=>({orgnr:"923609016",legalForm:"ASA",journalNumber:year+"000001",scope:"KONSERN",start:year+"-01-01",end:year+"-12-31",currency:"NOK",accountingStandard:"IFRS",accountId:year,sourceUrl:"https://data.brreg.no/regnskapsregisteret/regnskap/923609016/"+year,observations:[{metric:"operatingRevenue",sourceField:"resultatregnskapsResultat.driftsresultat.driftsinntekter.sumDriftsinntekter",currency:"NOK",value:revenue},{metric:"operatingResult",sourceField:"resultatregnskapsResultat.driftsresultat.driftsresultat",currency:"NOK",value:profit}]});
 const a=account("2024"),b=account("2025","120","9");const run=(x=a,y=b)=>compare(x,y);
 return [
 ["growth with margin contraction",()=>{const x=run();assert.equal(x.revenueGrowthBasisPoints,"2000");assert.equal(x.marginChangeBasisPoints,"-250");assert.equal(x.marginDirection,"decreased")}],
 ["currency mismatch",()=>assert.equal(run(a,{...b,currency:"USD"}).reason,"currency-mismatch")],
 ["scope mismatch",()=>assert.equal(run(a,{...b,scope:"SELSKAP"}).reason,"scope-not-consolidated")],
 ["accounting standard mismatch",()=>assert.equal(run(a,{...b,accountingStandard:"GENERAL"}).reason,"accounting-standard-mismatch")],
 ["identity mismatch",()=>assert.equal(run(a,{...b,orgnr:"987654321"}).reason,"identity-mismatch")],
 ["nonconsecutive period",()=>assert.equal(run(a,account("2026")).reason,"nonconsecutive-calendar-years")],
 ["missing revenue not zero",()=>assert.equal(run(a,account("2025",null)).reason,"missing-or-nonpositive-revenue")],
 ["zero revenue not ratio",()=>assert.equal(run(a,account("2025","0")).reason,"missing-or-nonpositive-revenue")],
 ["missing profit gives revenue only",()=>assert.equal(run(a,account("2025","120",null)).status,"revenue-only")],
 ["negative margin preserved",()=>assert.equal(run(a,account("2025","100","-5")).currentOperatingMarginBasisPoints,"-500")],
 ["exact decimal direction beyond JS safe integer",()=>assert.equal(run(account("2024","9007199254740993.01"),account("2025","9007199254740993.02")).revenueDirection,"increased")],
 ["duplicate metric cannot be selected",()=>assert.equal(run(a,{...b,observations:[...b.observations,b.observations[0]]}).reason,"missing-or-nonpositive-revenue")],
 ["incorrect source field blocked",()=>assert.equal(run(a,{...b,observations:b.observations.map(o=>({...o,sourceField:"other"}))}).reason,"missing-or-nonpositive-revenue")],
 ["source records distinct",()=>assert.equal(run(a,{...b,sourceUrl:a.sourceUrl}).reason,"missing-distinct-source-records")],
 ["exact flat margins",()=>assert.equal(run(a,account("2025","200","20")).marginDirection,"unchanged")],
 ["forged account provenance rejected",()=>{for(const patch of [{orgnr:"000000000"},{orgnr:"923609017"},{sourceUrl:"https://example.invalid/2025"},{accountId:"x"},{journalNumber:"x"},{legalForm:"unknown"}]){const x={...a,...(patch.orgnr?{orgnr:patch.orgnr}: {})},y={...b,...patch};assert.equal(run(x,y).reason,"invalid-account-provenance")}}],
 ["legal form continuity required",()=>assert.equal(run(a,{...b,legalForm:"AS"}).reason,"legal-form-mismatch")],
 ["comparison carries exact record metadata",()=>{const r=run();assert.equal(r.sourceRecords[0].journalNumber,a.journalNumber);assert.equal(r.sourceRecords[1].orgnr,b.orgnr);assert.equal(r.sourceRecords[1].scope,"KONSERN");assert.equal(r.sourceRecords[1].currency,"NOK")}],
 ["input not mutated",()=>{const before=JSON.stringify([a,b]);run();assert.equal(JSON.stringify([a,b]),before)}]
 ];
}

for(const [name,run] of checks(assert,compareAnnualOperatingPerformance))test(name,run);
