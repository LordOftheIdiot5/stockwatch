import test from 'node:test';
import assert from 'node:assert/strict';
import {acquirePrhXml} from '../scripts/shared-prh-xml-acquisition.mjs';

function cases(assert,acquire){
 const base={businessId:"0210733-8",financialDate:"2026-09-30",signal:{aborted:false},maxBytes:64};
 function fake({status=200,type="application/xml",length=null,chunks=[new Uint8Array([60,120,47,62])],redirect=false,otherUrl=false}={}){
  let i=0;const state={calls:0,cancelled:false,released:false};
  const fetcher=async(url,options)=>{state.calls++;state.url=url;state.options=options;return {status,redirected:redirect,url:otherUrl?"https://example.invalid/":url,headers:{get:k=>({"content-type":type,"content-length":length,"retry-after":"60","etag":"test-tag"}[k]??null)},body:{getReader:()=>({read:async()=>i<chunks.length?{done:false,value:chunks[i++]}:{done:true},cancel:async()=>{state.cancelled=true},releaseLock:()=>{state.released=true}})}}};
  return {state,fetcher};
 }
 return [
 ["bytes preserved, fixed read-only URL, no redirects",async()=>{const f=fake({chunks:[new Uint8Array([60,120]),new Uint8Array([47,62])]});const r=await acquire(f.fetcher,base);assert.equal(r.status,"raw-unvalidated");assert.equal([...r.bytes].join(","),"60,120,47,62");assert.equal(f.state.options.method,"GET");assert.equal(f.state.options.redirect,"error");assert.equal(f.state.released,true)}],
 ["wrong ID rejected before fetch",async()=>{const f=fake();await assert.rejects(()=>acquire(f.fetcher,{...base,businessId:"0210733-9"}),/invalid_checksum/);assert.equal(f.state.calls,0)}],
 ["invalid date rejected",async()=>{await assert.rejects(()=>acquire(fake().fetcher,{...base,financialDate:"2026-02-30"}),/invalid_date/)}],
 ["source denial and throttle deferred without retry",async()=>{for(const status of [403,429,503]){const f=fake({status});const r=await acquire(f.fetcher,base);assert.equal(r.status,"deferred");assert.equal(r.retryAfter,"60");assert.equal(f.state.calls,1)}}],
 ["not found distinct from valid data",async()=>assert.equal((await acquire(fake({status:404}).fetcher,base)).status,"not-found")],
 ["redirected or mismatched URL blocked",async()=>{await assert.rejects(()=>acquire(fake({redirect:true}).fetcher,base),/unexpected_response_url/);await assert.rejects(()=>acquire(fake({otherUrl:true}).fetcher,base),/unexpected_response_url/)}],
 ["HTML and JSON rejected",async()=>{for(const type of ["text/html","application/json"])await assert.rejects(()=>acquire(fake({type}).fetcher,base),/unsupported_media_type/)}],
 ["advertised size cap enforced",async()=>await assert.rejects(()=>acquire(fake({length:"65"}).fetcher,base),/invalid_content_length/)],
 ["stream cap enforced and cancelled",async()=>{const f=fake({chunks:[new Uint8Array(40),new Uint8Array(30)]});await assert.rejects(()=>acquire(f.fetcher,base),/response_too_large/);assert.equal(f.state.cancelled,true);assert.equal(f.state.released,true)}],
 ["empty body blocked",async()=>await assert.rejects(()=>acquire(fake({chunks:[]}).fetcher,base),/empty_response/)],
 ["aborted or absent signal blocked",async()=>{await assert.rejects(()=>acquire(fake().fetcher,{...base,signal:{aborted:true}}),/invalid_request_or_signal/);await assert.rejects(()=>acquire(fake().fetcher,{...base,signal:null}),/invalid_request_or_signal/)}],
 ["non-success unexpected status fails",async()=>await assert.rejects(()=>acquire(fake({status:500}).fetcher,base),/unexpected_http_status/)]
 ];
}

for(const [name,run] of cases(assert,acquirePrhXml))test(name,run);
