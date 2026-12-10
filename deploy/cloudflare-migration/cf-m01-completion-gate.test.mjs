import test from 'node:test';
import assert from 'node:assert/strict';
import {runCases} from './cf-m01-completion-gate-cases.mjs';
for(const row of runCases())test(row.name,()=>assert.equal(row.pass,true,row.decision));
