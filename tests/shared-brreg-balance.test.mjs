import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import {balanceDiagnostic} from "../scripts/shared-brreg-balance.mjs";
const fields={totalAssets:"eiendeler.sumEiendeler",totalEquity:"egenkapitalGjeld.egenkapital.sumEgenkapital",totalLiabilities:"egenkapitalGjeld.gjeldOversikt.sumGjeld"};
const account=(a="100",e="40",l="60")=>({accountId:"101",journalNumber:"202500001",orgnr:"923609016",legalForm:"ASA",scope:"KONSERN",start:"2024-01-01",end:"2024-12-31",currency:"NOK",accountingStandard:"IFRS",sourceUrl:"https://data.brreg.no/regnskapsregisteret/regnskap/923609016/101",observations:Object.entries(fields).map(([metric,sourceField],i)=>({metric,sourceField,value:[a,e,l][i],currency:"NOK"}))});
test("exact arithmetic never promotes liability semantics or leverage",()=>{const a=account(),before=JSON.stringify(a),r=balanceDiagnostic(a);assert.equal(r.residual,"0");assert.equal(r.arithmeticStatus,"exact-arithmetic");assert.equal(r.reported.brregReportedSumGjeld.value,"60");assert.equal(r.canonicalTotalLiabilities,null);assert.equal(r.leverageEligible,false);assert.equal(JSON.stringify(a),before)});
test("large retained divergences are signed, not automatically repaired",()=>{for(const [a,e,l,r] of [["211512000000","109129000000","29005000000","73378000000"],["79575000000","27813000000","73125000000","-21363000000"],["89966000000","53372000000","38604000000","-2010000000"],["228038000000","81772000000","147098000000","-832000000"]]){const d=balanceDiagnostic(account(a,e,l));assert.equal(d.residual,r);assert.equal(d.arithmeticStatus,"unreconciled");assert.equal(d.roundingCompatible,null);assert.equal(d.leverageEligible,false)}});
test("documented rounding bound is not source verification",()=>{const q={assets:"1",equity:"1",sumGjeld:"1",evidenceUrl:"https://example.invalid/fixture"};for(const [a,ok] of [["101",true],["102",false],["98",false],["103",false]]){const d=balanceDiagnostic(account(a),{roundingQuanta:q});assert.equal(d.roundingCompatible,ok);assert.equal(d.semanticStatus,"unverified");assert.equal(d.leverageEligible,false)}assert.equal(balanceDiagnostic(account("102"),{roundingQuanta:{...q,sumGjeld:"2"}}).roundingCompatible,true);assert.equal(balanceDiagnostic(account("100.000000000001")).residual,"0.000000000001");assert.throws(()=>balanceDiagnostic(account(),{roundingQuanta:{...q,assets:"0"}}),/invalid_rounding/)});
test("explicit zero and missing remain distinct; no inferred precision",()=>{assert.equal(balanceDiagnostic(account("0","0","0")).residual,"0");const d=balanceDiagnostic(account("100","40",null));assert.equal(d.arithmeticStatus,"missing");assert.equal(d.residual,null);assert.equal(d.reported.brregReportedSumGjeld.value,null)});
test("forged identity, duplicate fields and currency drift rejected",()=>{for(const patch of [{orgnr:"000000000"},{sourceUrl:"https://example.invalid/"},{scope:"unknown"},{accountId:"x"}])assert.throws(()=>balanceDiagnostic({...account(),...patch}),/invalid_account_identity/);let a=account();a.observations.push(a.observations[0]);assert.throws(()=>balanceDiagnostic(a),/duplicate_balance_field/);a=account();a.observations[0].currency="USD";assert.throws(()=>balanceDiagnostic(a),/balance_field_mismatch/)});
test("frozen BRREG snapshot hashes and all 150 balance diagnostics reconcile",()=>{
 const read=p=>readFileSync(new URL("../"+p,import.meta.url));
 const index=JSON.parse(read("docs/research/snapshots/brreg-2026-12-09-index.json"));let n=0,zero=0,positive=0,negative=0;
 const ids=new Set(),hist={};
 for(const b of index.batches){const raw=read(b.path);assert.equal(createHash("sha1").update("blob "+raw.length+"\0").update(raw).digest("hex"),b.blob);
  for(const issuer of JSON.parse(raw).issuers)for(const a of issuer.accounts){assert.equal(a.orgnr,issuer.orgnr);const id=a.orgnr+":"+a.accountId;assert.ok(!ids.has(id));ids.add(id);const d=balanceDiagnostic(a);assert.notEqual(d.residual,null);n++;assert.equal(d.leverageEligible,false);const v=BigInt(d.residual),abs=String(v<0n?-v:v);hist[abs]=(hist[abs]??0)+1;if(v===0n)zero++;else if(v>0n)positive++;else negative++}
 }
 assert.deepEqual({n,zero,positive,negative},{n:150,zero:106,positive:29,negative:15});
 assert.deepEqual(hist,{"0":106,"1":1,"1000":7,"2000":1,"3000":1,"1000000":20,"2000000":10,"832000000":1,"2010000000":1,"21363000000":1,"73378000000":1});
 console.log("BRREG_BALANCE_DIAGNOSTIC",JSON.stringify({n,zero,positive,negative,canonicalLiabilitiesEligible:0}));
});
