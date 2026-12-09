import test from 'node:test';
import assert from 'node:assert/strict';
import {compareReportedAmounts} from '../scripts/shared-transaction-comparison.mjs';

function examplePair(){
 const common={transactionId:"synthetic:001",scopeId:"whole-business",basis:"equity-value",currency:"USD",minorUnits:"15000000000",exponent:2,precisionMinorUnits:"1",measurementStatus:"final",measurementDate:"2025-06-30",publishedDate:"2025-07-02",section:"Synthetic note"};
 return [{...common,entityId:"synthetic:A",documentId:"synthetic:buyer",role:"buyer",sourceUrl:"https://example.invalid/buyer"},{...common,entityId:"synthetic:B",documentId:"synthetic:seller",role:"seller",sourceUrl:"https://example.invalid/seller"}];
}

function cases(assert,compare){
 const change=(k,v)=>{const [a,b]=examplePair();return compare(a,{...b,[k]:v})};
 return [
 ["identical basis and amount",()=>{const r=compare(...examplePair());assert.equal(r.status,"comparable-reported-amounts");assert.equal(r.differenceMinorUnits,"0")}],
 ["large amounts retain exact integer precision",()=>{const [a,b]=examplePair();assert.equal(compare({...a,minorUnits:"900719925474099312345"},{...b,minorUnits:"900719925474099312344"}).differenceMinorUnits,"1")}],
 ["different accounting definitions not compared",()=>{const r=change("basis","net-proceeds");assert.equal(r.differenceMinorUnits,null);assert.ok(r.reasons.includes("different-basis"))}],
 ["different transaction scope blocked",()=>{assert.ok(change("scopeId","partial-interest").reasons.includes("different-scopeId"))}],
 ["currency and date differences blocked",()=>{assert.ok(change("currency","NOK").reasons.includes("different-currency"));assert.ok(change("measurementDate","2025-06-29").reasons.includes("different-measurementDate"))}],
 ["rounded amounts not exact comparisons",()=>{assert.ok(change("precisionMinorUnits","1000000").reasons.includes("exact-precision-required"))}],
 ["unknown amounts and nonfinal terms not compared",()=>{assert.equal(change("minorUnits",null).differenceMinorUnits,null);assert.equal(change("measurementStatus","estimated").differenceMinorUnits,null)}],
 ["distinct counterparties and disclosures required",()=>{const [a,b]=examplePair();assert.ok(compare(a,{...b,entityId:a.entityId}).reasons.includes("counterparty-identity"));assert.ok(compare(a,{...b,documentId:a.documentId}).reasons.includes("independent-document-required"))}],
 ["malformed amount and date rejected",()=>{assert.throws(()=>change("minorUnits","1.50"),/invalid_amount/);assert.throws(()=>change("measurementDate","2025-02-30"),/invalid_measurementDate/)}],
 ["preserves original inputs without mutation",()=>{const [a,b]=examplePair(),before=JSON.stringify([a,b]);const r=compare(a,b);r.left.minorUnits="0";assert.equal(JSON.stringify([a,b]),before)}],
 ["different transaction and unit scales not compared",()=>{assert.equal(change("transactionId","synthetic:002").differenceMinorUnits,null);assert.equal(change("exponent",0).differenceMinorUnits,null)}],
 ["signed amounts remain signed",()=>{const [a,b]=examplePair();assert.equal(compare({...a,minorUnits:"-2"},{...b,minorUnits:"3"}).differenceMinorUnits,"-5")}],
 ["invalid source reference rejected",()=>{assert.throws(()=>change("sourceUrl","https://user@example.invalid/seller"),/invalid_source/);assert.throws(()=>change("sourceUrl","http://example.invalid"),/invalid_source/)}]
 ];
}

for(const [name,run] of cases(assert,compareReportedAmounts))test(name,run);
