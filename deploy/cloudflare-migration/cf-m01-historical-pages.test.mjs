import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runCases} from './cf-m01-historical-pages-cases.mjs';
const f=JSON.parse(readFileSync(new URL('./cf-m01-historical-pages-receipt.json',import.meta.url),'utf8'));
for(const x of runCases(f))test(x.name,()=>assert.equal(x.pass,true));
