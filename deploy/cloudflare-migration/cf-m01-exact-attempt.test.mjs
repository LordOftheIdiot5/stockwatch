import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runCases} from './cf-m01-exact-attempt-cases.mjs';
const f=JSON.parse(readFileSync(new URL('./cf-m01-exact-attempt-fixture.json',import.meta.url),'utf8'));
for(const x of await runCases(f))test(x.name,()=>assert.equal(x.pass,true));
