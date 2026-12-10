import test from 'node:test';
import assert from 'node:assert/strict';
import {normalizePrhRegistrationPage} from '../scripts/shared-prh-discovery.mjs';

function checks(assert,normalize){
 const q={start:"2026-12-01",end:"2026-12-01"};
 const base={businessId:"0210733-8",financialDate:"2026-09-30",registrationDate:"2026-12-01"};
 const run=(rows,total=rows.length,query=q)=>normalize(JSON.stringify({totalResults:total,financials:rows}),query);
 return [
 ["separate registration and financial date",()=>{const x=run([base]);assert.equal(x.entries[0].financialDate,"2026-09-30");assert.equal(x.entries[0].registrationDate,"2026-12-01")}],
 ["zero response is valid but not financial coverage",()=>assert.equal(run([]).entryCount,0)],
 ["same business multiple periods retained",()=>assert.equal(run([base,{...base,financialDate:"2025-09-30"}]).entryCount,2)],
 ["duplicate tuples rejected",()=>assert.throws(()=>run([base,base]),/duplicate_registration/)],
 ["bad checksum rejected",()=>assert.throws(()=>run([{...base,businessId:"0210733-9"}]),/invalid_checksum/)],
 ["outside window rejected",()=>assert.throws(()=>run([{...base,registrationDate:"2026-12-02"}]),/invalid_dates/)],
 ["invalid date rejected",()=>assert.throws(()=>run([{...base,financialDate:"2026-02-30"}]),/invalid_dates/)],
 ["inconsistent total rejected",()=>assert.throws(()=>run([base],0),/invalid_page/)],
 ["additional payload fields stripped",()=>assert.equal(Object.hasOwn(run([{...base,unreviewed:"omit"}]).entries[0],"unreviewed"),false)],
 ["reported total is not current page count",()=>{const x=run([base],250);assert.equal(x.reportedTotal,250);assert.equal(x.entryCount,1)}]
 ];
}

for(const [name,run] of checks(assert,normalizePrhRegistrationPage))test(name,run);
