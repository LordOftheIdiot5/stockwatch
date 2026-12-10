import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {classify} from './cf-m01-release-boundary.mjs';
const contract=JSON.parse(readFileSync(new URL('./cf-m01-release-boundary-contract.json',import.meta.url),'utf8'));
const cases=JSON.parse(readFileSync(new URL('./cf-m01-release-boundary-cases.json',import.meta.url),'utf8'));
function expand(c,contract){
 if(Object.hasOwn(c,"input"))return c.input;
 const rows=contract.entries.map(x=>({path:x.path,status:"A",oldSha:null,oldMode:null,newSha:x.sha,newMode:x.mode}));
 const exact={event:"push",ref:"refs/heads/main",before:contract.baseCommit,after:contract.stagingCommit,complete:true,changes:rows};
 const {kind,value}=c.change;
 const ch=kind==="exact"?rows:kind==="reverse"?[...rows].reverse():kind==="dropFirst"?rows.slice(1):kind==="append"?[...rows,value]:kind==="empty"?[]:kind==="null"?null:kind==="replaceFirst"?[value,...rows.slice(1)]:undefined;
 if(ch===undefined)throw Error("unknown case");
 return {...exact,...c.delta,changes:ch};
}
for(const c of cases)test(c.name,()=>{const input=expand(c,contract);const before=JSON.stringify(input);const actual=classify(input,contract);assert.equal(actual.decision,c.expected);assert.equal(actual.authorizesExecution,false);assert.equal(JSON.stringify(input),before);});
for(const bad of [null,{}, {...contract,entries:[]},{...contract,entries:[null,...contract.entries.slice(1)]},{...contract,entries:[contract.entries[1],...contract.entries.slice(1)]}])test('invalid trusted contract is held',()=>{assert.equal(classify(expand(cases[0],contract),bad).decision,'hold');});
