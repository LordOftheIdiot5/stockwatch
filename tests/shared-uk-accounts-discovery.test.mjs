import test from 'node:test';
import assert from 'node:assert/strict';
import {selectUkDailyArchives} from '../scripts/shared-uk-accounts-discovery.mjs';

function cases(assert,fn){
 const prefix="https://download.companieshouse.gov.uk/Accounts_Bulk_Data-";
 const url=d=>prefix+d+".zip";
 const run=(links,opts={})=>fn(links,{asOf:"2026-12-10",...opts});
 return [
 ["seven calendar dates only",()=>{const r=run([url("2026-12-03"),url("2026-12-04"),url("2026-12-10")]);assert.equal(r.entries.length,2);assert.equal(r.counts.stale,1)}],
 ["future dates excluded",()=>assert.equal(run([url("2026-12-11")]).counts.future,1)],
 ["exact duplicate counted once",()=>{const r=run([url("2026-12-09"),url("2026-12-09")]);assert.equal(r.entries.length,1);assert.equal(r.counts.duplicates,1)}],
 ["foreign host and query suffix excluded",()=>assert.equal(run([url("2026-12-09").replace("download.companieshouse.gov.uk","example.invalid"),url("2026-12-09")+"?foo=1"]).counts.ignored,2)],
 ["monthly links excluded",()=>assert.equal(run(["https://download.companieshouse.gov.uk/Accounts_Monthly_Data-November2026.zip"]).entries.length,0)],
 ["invalid date rejected",()=>assert.throws(()=>run([url("2026-02-30")]),/invalid_archive_date/)],
 ["deterministic date order",()=>assert.equal(run([url("2026-12-09"),url("2026-12-04")]).entries[0].archiveDate,"2026-12-04")],
 ["empty catalogue is valid",()=>assert.equal(run([]).counts.candidates,0)],
 ["narrower window allowed",()=>assert.equal(run([url("2026-12-08")],{lookbackDays:2}).entries.length,0)],
 ["pre-policy dates and excessive windows rejected",()=>{assert.throws(()=>run([],{lookbackDays:8}),/invalid_catalogue/);assert.throws(()=>run([],{asOf:"2026-12-07"}),/invalid_catalogue/)}],
 ["listing is not download confirmation",()=>assert.equal(run([url("2026-12-09")]).entries[0].downloadVerified,false)]
 ];
}

for(const [name,run] of cases(assert,selectUkDailyArchives))test(name,run);
