import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {normalizeIssuer} from "../scripts/shared-edgar.mjs";
import {annualHistoryCoverage} from "../scripts/shared-sec-history-coverage.mjs";
const cik="0000000001",last="2026-12-09T00:00:00Z";
function row(tag,year,patch={}){
 const r={cik,taxonomy:"us-gaap",tag,unit:"USD",start:year+"-01-01",end:year+"-12-31",filed:(year+1)+"-03-01",accession:"0000000001-"+String(year+1).slice(-2)+"-000001",form:"10-K",value:100,...patch};
 r.id=["sec:"+cik+":us-gaap:"+r.tag,r.unit,r.start??"",r.end,r.accession].join("|");
 r.sourceUrl="https://www.sec.gov/Archives/edgar/data/1/"+r.accession.replaceAll("-","")+"/"+r.accession+"-index.htm";return r;
}
const complete=y=>["Revenues","NetIncomeLoss","NetCashProvidedByUsedInOperatingActivities","PaymentsToAcquirePropertyPlantAndEquipment"].map(t=>row(t,y));
const snap=observations=>({schemaVersion:1,cik,taxonomy:"us-gaap",lastSuccess:last,lastAttempt:last,collectionStatus:"ok",sourceUrl:"https://www.sec.gov/search-filings/edgar-application-programming-interfaces",observations});
const calc=(rows,asOf="2026-12-09")=>annualHistoryCoverage(snap(rows),{asOf});
test("five-year presence and same-filing readiness, gaps break consecutive runs",()=>{const rows=[2019,2021,2022,2023,2024,2025].flatMap(complete);const d=calc(rows);assert.equal(d.longestCommonPresenceRun,5);assert.equal(d.longestSelectedCalculationRun,5);assert.equal(d.commonPresenceYears.length,6)});
test("cross-filing presence not calculation readiness",()=>{const rows=complete(2025);rows[3]=row(rows[3].tag,2025,{accession:"0000000001-26-000002",filed:"2026-04-01",form:"10-K/A"});const d=calc(rows);assert.deepEqual(d.commonPresenceYears,[2025]);assert.deepEqual(d.selectedFilingCalculationYears,[])});
test("missing capex not zero and future filings excluded",()=>{const d=calc([...complete(2024).slice(0,3),...complete(2025)],"2025-12-31");assert.deepEqual(d.metricYears.revenue,[2024]);assert.deepEqual(d.metricYears.capex,[]);assert.deepEqual(d.commonPresenceYears,[])});
test("multiple annual periods in same end year withheld from joint coverage",()=>{const d=calc([...complete(2025),row("Revenues",2025,{start:"2024-12-30"})]);assert.equal(d.years[0].exactPeriods,2);assert.deepEqual(d.commonPresenceYears,[])});
test("negative capex not calculation-ready; malformed unrelated data rejected",()=>{const rows=complete(2025);rows[3].value=-1;assert.equal(calc(rows).longestSelectedCalculationRun,0);assert.throws(()=>calc([...rows,{...row("Assets",2025,{start:null}),value:null}]),/invalid_observation/)});
test("all retained SEC issuers: history coverage and historical cutoff invariants",()=>{
 const read=p=>JSON.parse(readFileSync(new URL("../"+p,import.meta.url),"utf8")),idx=read("data/sec-companyfacts/index.json");
 const counts={issuers:0,observations:0,commonFive:0,commonTen:0,calculationFive:0,calculationTen:0};
 for(const [c,m] of Object.entries(idx.issuers)){
  const s=normalizeIssuer(idx,read(m.path),c),cutoff=s.lastSuccess.slice(0,10);
  counts.issuers++;counts.observations+=s.observations.length;
  const d=annualHistoryCoverage(s,{asOf:cutoff});
  assert.ok(d.longestSelectedCalculationRun<=d.longestCommonPresenceRun);
  for(const y of d.selectedFilingCalculationYears)assert.ok(d.commonPresenceYears.includes(y));
  for(const y of d.commonPresenceYears)for(const arr of Object.values(d.metricYears))assert.ok(arr.includes(y));
  assert.equal(d.years.length,new Set(d.years.map(x=>x.year)).size);
  if(d.longestCommonPresenceRun>=5)counts.commonFive++;if(d.longestCommonPresenceRun>=10)counts.commonTen++;
  if(d.longestSelectedCalculationRun>=5)counts.calculationFive++;if(d.longestSelectedCalculationRun>=10)counts.calculationTen++;
  if(cutoff>="2024-12-31"){const past=annualHistoryCoverage(s,{asOf:"2024-12-31"});assert.ok(past.years.every(y=>y.year<=2024));}
 }
 assert.equal(counts.issuers,Object.keys(idx.issuers).length);assert.equal(counts.observations,Object.values(idx.issuers).reduce((n,m)=>n+m.records,0));
 assert.ok(counts.calculationFive<=counts.commonFive&&counts.commonTen<=counts.commonFive&&counts.calculationTen<=counts.calculationFive);
 console.log("SEC_ANNUAL_HISTORY_COVERAGE",JSON.stringify(counts));
});
