import test from 'node:test';
import assert from 'node:assert/strict';
import {acquirePortBytes as acquire,PORT_URL} from './port-throughput-acquire.mjs';
const acquirePortBytes=(f,opts={})=>acquire(f,{checkedAt:'2026-12-08T00:00:00.000Z',...opts});
const bytes=new TextEncoder().encode('[{},[]]');
function response(chunks=[bytes],overrides={}){
  const body=new ReadableStream({start(c){for(const b of chunks)c.enqueue(b);c.close();}});
  return {status:200,url:PORT_URL,redirected:false,headers:new Headers({'content-type':'application/json'}),body,...overrides};
}
test('one exact GET, no redirects and unchanged bytes',async()=>{
  let calls=0;
  const got=await acquirePortBytes(async(url,opts)=>{
    calls++;assert.equal(url,PORT_URL);assert.equal(opts.method,'GET');assert.equal(opts.redirect,'manual');assert.equal(opts.headers.Accept,'application/json');return response([bytes.slice(0,2),bytes.slice(2)]);
  });
  assert.equal(calls,1);assert.deepEqual(got,bytes);
});
test('HTTP failure is not retried',async()=>{
  let calls=0;await assert.rejects(acquirePortBytes(async()=>{calls++;return response([],{status:503});}),/unexpected-response/);assert.equal(calls,1);
});
test('redirected or wrong URL rejected',async()=>{
  for(const override of [{redirected:true},{url:'https://example.com/'}])await assert.rejects(acquirePortBytes(async()=>response([],override)),/unexpected-response/);
});
test('wrong content type rejected',async()=>{
  await assert.rejects(acquirePortBytes(async()=>response([],{headers:new Headers({'content-type':'text/html'})})),/unexpected-content-type/);
});
test('oversize declared or streamed body rejected',async()=>{
  await assert.rejects(acquirePortBytes(async()=>response([bytes],{headers:new Headers({'content-type':'application/json','content-length':'100'})}),{maxBytes:10}),/response-limit/);
  await assert.rejects(acquirePortBytes(async()=>response([bytes,bytes]),{maxBytes:10}),/response-limit/);
});
test('empty body rejected',async()=>{
  await assert.rejects(acquirePortBytes(async()=>response([])),/empty-body/);
});
test('deadline aborts a pending fetch',async()=>{
  let signal;await assert.rejects(acquirePortBytes(async(_,opts)=>{signal=opts.signal;return new Promise((_,reject)=>signal.addEventListener('abort',()=>reject(Error('aborted')),{once:true}));},{timeoutMs:20}),/review-timeout/);assert.equal(signal.aborted,true);
});
test('deadline cancels a stalled body',async()=>{
  let cancelled=false;const body=new ReadableStream({cancel(){cancelled=true;}});
  await assert.rejects(acquirePortBytes(async()=>response([],{body}),{timeoutMs:20}),/review-timeout/);assert.equal(cancelled,true);
});
test('invalid budget rejected before fetch',async()=>{
  let calls=0;await assert.rejects(acquirePortBytes(async()=>{calls++;},{maxBytes:1500001}),/invalid-review-budget/);assert.equal(calls,0);
});
