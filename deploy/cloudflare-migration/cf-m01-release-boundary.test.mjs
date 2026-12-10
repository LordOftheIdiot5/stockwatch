import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {classify} from './cf-m01-release-boundary.mjs';
const contract=JSON.parse(readFileSync(new URL('./cf-m01-release-boundary-contract.json',import.meta.url),'utf8'));
const cases=JSON.parse(readFileSync(new URL('./cf-m01-release-boundary-cases.json',import.meta.url),'utf8'));
for(const [name,input,expected] of cases)test(name,()=>{const before=JSON.stringify(input);const actual=classify(input,contract);assert.equal(actual.decision,expected);assert.equal(actual.authorizesExecution,false);assert.equal(JSON.stringify(input),before);});
