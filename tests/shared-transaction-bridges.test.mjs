import test from 'node:test';
import assert from 'node:assert/strict';
import {calculateSyntheticBridge} from '../scripts/shared-transaction-bridges.mjs';

function bridgeFixture(formula="net-acquisition-cash",values={cashPaid:"10000000000",cashAcquired:"1500000000"}){
 const x={dataset:"synthetic",formula,transactionId:"synthetic:deal",scopeId:"synthetic:whole",measurementDate:"2025-06-30",currency:"USD",exponent:2};
 const components=Object.fromEntries(Object.entries(values).map(([k,v])=>[k,{componentId:"synthetic:"+k,documentId:"synthetic:filing",section:"Synthetic example "+k,transactionId:x.transactionId,scopeId:x.scopeId,measurementDate:x.measurementDate,currency:x.currency,exponent:x.exponent,measurementStatus:"final",precisionMinorUnits:"1",minorUnits:v}]));
 return {...x,components};
}

function bridgeTests(assert,calc){
 const edit=(key,value)=>{const x=bridgeFixture();Object.assign(x.components.cashAcquired,{[key]:value});return calc(x)};
 return [
 ["cash paid net of acquired cash",()=>{const r=calc(bridgeFixture());assert.equal(r.calculatedMinorUnits,"8500000000");assert.equal(r.evidence[0].reportedMinorUnits,"10000000000")}],
 ["simplified EV uses explicitly defined components",()=>{const r=calc(bridgeFixture("illustrative-enterprise-value",{equityValue:"10000000000",definedDebt:"4000000000",definedCash:"1000000000"}));assert.equal(r.calculatedMinorUnits,"13000000000")}],
 ["goodwill includes NCI and prior interests",()=>{const r=calc(bridgeFixture("goodwill-residual",{considerationTransferred:"6000",noncontrollingInterest:"2000",priorInterestFairValue:"1000",identifiableNetAssets:"7000"}));assert.equal(r.calculatedMinorUnits,"2000")}],
 ["missing component never replaced by zero",()=>{const x=bridgeFixture();delete x.components.cashAcquired;const r=calc(x);assert.equal(r.calculatedMinorUnits,null);assert.ok(r.missing.includes("cashAcquired"))}],
 ["explicit zero is valid",()=>{assert.equal(edit("minorUnits","0").calculatedMinorUnits,"10000000000")}],
 ["unknown amount is not zero",()=>{assert.equal(edit("minorUnits",null).status,"insufficient-input")}],
 ["incompatible currency and scope",()=>{assert.equal(edit("currency","NOK").calculatedMinorUnits,null);assert.equal(edit("scopeId","synthetic:partial").calculatedMinorUnits,null)}],
 ["incompatible measurement date or scale",()=>{assert.equal(edit("measurementDate","2025-06-29").calculatedMinorUnits,null);assert.equal(edit("exponent",0).calculatedMinorUnits,null)}],
 ["nonfinal and rounded inputs cannot yield exact result",()=>{assert.equal(edit("measurementStatus","estimated").calculatedMinorUnits,null);assert.equal(edit("precisionMinorUnits","100").calculatedMinorUnits,null)}],
 ["exact integer arithmetic beyond JavaScript safe numbers",()=>{assert.equal(calc(bridgeFixture("net-acquisition-cash",{cashPaid:"900719925474099312345",cashAcquired:"900719925474099312344"})).calculatedMinorUnits,"1")}],
 ["negative goodwill residual retained without gain inference",()=>{const r=calc(bridgeFixture("goodwill-residual",{considerationTransferred:"100",noncontrollingInterest:"0",priorInterestFairValue:"0",identifiableNetAssets:"110"}));assert.equal(r.calculatedMinorUnits,"-10");assert.equal(r.status,"calculated")}],
 ["negative net assets supported",()=>{assert.equal(calc(bridgeFixture("goodwill-residual",{considerationTransferred:"100",noncontrollingInterest:"0",priorInterestFairValue:"0",identifiableNetAssets:"-10"})).calculatedMinorUnits,"110")}],
 ["malformed amount and negative magnitude reject",()=>{assert.throws(()=>edit("minorUnits","1.5"),/invalid_component_amount/);assert.throws(()=>edit("minorUnits","-1"),/negative_magnitude/)}],
 ["unsupported formula and unexpected components rejected",()=>{assert.throws(()=>calc({...bridgeFixture(),formula:"arbitrary"}),/invalid_bridge/);const x=bridgeFixture();x.components.tax=0;assert.throws(()=>calc(x),/unexpected_component/)}],
 ["non-synthetic input and identifiers rejected",()=>{assert.throws(()=>calc({...bridgeFixture(),dataset:"real"}),/invalid_bridge/);assert.throws(()=>edit("documentId","real:filing"),/invalid_component/)}],
 ["duplicate component identity rejected",()=>{assert.throws(()=>edit("componentId","synthetic:cashPaid"),/duplicate_component_id/)}],
 ["inputs retained without mutation",()=>{const x=bridgeFixture(),before=JSON.stringify(x);const r=calc(x);r.evidence[0].reportedMinorUnits="0";assert.equal(JSON.stringify(x),before)}]
 ];
}

for(const [name,run] of bridgeTests(assert,calculateSyntheticBridge))test(name,run);
