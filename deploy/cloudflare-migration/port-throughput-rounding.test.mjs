import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {roundPortValue,normalizePortRows} from './port-throughput-replay.mjs';
const python=process.env.PORT_REVIEW_PYTHON||'python';
test('matches Python binary64 round(x, 3) on boundary and deterministic corpus',()=>{
  const values=[Number.MIN_VALUE,1e-300,0.00049,0.0005,0.00051,0.0015,1.0625,1.1875,1.2345,2.6755,999999999999.9995,1e12];
  let seed=123456789;
  const rng=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/2**32;};
  for(let i=0;i<5000;i++){
    const scale=10**Math.floor(rng()*13);
    const v=Math.max(Number.MIN_VALUE,Math.floor(rng()*scale)+(Math.floor(rng()*1000)+0.5)/1000);
    values.push(v);
  }
  const p=spawnSync(python,['-B','-c','import json,sys; print(json.dumps([round(x,3) for x in json.load(sys.stdin)]))'],{input:JSON.stringify(values),encoding:'utf8',timeout:10000,maxBuffer:1000000});
  assert.equal(p.status,0);const expected=JSON.parse(p.stdout);
  values.forEach((v,i)=>assert.equal(roundPortValue(v),expected[i],String(v)));
});
test('binary ties, non-ties and input bounds',()=>{
  assert.equal(roundPortValue(1.0625),1.062);assert.equal(roundPortValue(1.1875),1.188);
  for(const x of [0,-1,Infinity,NaN,1e12+1,'1'])assert.throws(()=>roundPortValue(x),/invalid-round-input/);
});
test('raw conflicts are still rejected even if rounded values agree',()=>{
  const r={indicator:{id:'IS.SHP.GOOD.TU'},countryiso3code:'WLD',date:'2024',value:1.0001};
  assert.throws(()=>normalizePortRows([{pages:1},[r,{...r,value:1.0002}]]),/conflicting-duplicate/);
});
