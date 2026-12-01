import test from 'node:test';
import assert from 'node:assert/strict';
import {select,collect,render,tradeURL} from './nasdaq-display.mjs';
const t={symbol:"ALFA",orderbook:"TX364",isin:"SE0000695876",mic:"XSTO",currency:"SEK"};
const now=Date.parse("2026-12-01T12:10:00Z");
const row={isin:t.isin,name:t.symbol,publicationVenue:t.mic,executionVenue:t.mic,ccy:t.currency,txnIdCode:"1",cancelled:"",orderbook:"On",priceNotation:"MONE",mmtFlag:"12-------PH---",executionTime:"2026-12-01T11:50:00Z",publicationTime:"2026-12-01T11:50:00Z",price:"551.60",volume:"20"};
const obj=rows=>({status:{rCode:200,timestamp:"2026-12-01T12:10:00Z"},data:{trades:{rows}}});
test("exact identity and delay",()=>{assert.equal(select(obj([row]),t,now).price,"551.60");for(const change of [{isin:"wrong"},{ccy:"EUR"},{name:"OTHER"},{executionVenue:"MSTO"},{publicationTime:"2026-12-01T12:00:00Z"},{cancelled:"true"},{orderbook:"Off"}])assert.equal(select(obj([{...row,...change}]),t,now),null)});
test("cancellation and ambiguous price",()=>{assert.equal(select(obj([row,{...row,cancelled:"true"}]),t,now),null);assert.equal(select(obj([row,{...row,txnIdCode:"2",price:"552"}]),t,now),null)});
test("denial stops requests",async()=>{let calls=0;const r=await collect([t,t],async()=>{calls++;return new Response("",{status:403})},()=>now);assert.equal(calls,1);assert.equal(r[0].status,"HTTP 403");assert.equal(r[1].status,"source requests stopped")});
test("real response shape and rendering",async()=>{const r=await collect([t],async url=>{assert.equal(url,tradeURL(t));return Response.json(obj([row]))},()=>now);assert.equal(r[0].price,"551.60");const page=render(r,"XSTO",now);assert.match(page,/Data Delayed 15 minutes/);assert.match(page,/551.60 SEK/);assert.match(render([{...t,symbol:"<script>",status:"unavailable"}],"XSTO",now),/&lt;script&gt;/)});

test("manual redirect mode supported by Cloudflare; redirects never followed",async()=>{let calls=0;const r=await collect([t,t],async(url,options)=>{calls++;assert.equal(options.redirect,"manual");return new Response(null,{status:302,headers:{location:"https://example.com"}})},()=>now);assert.equal(calls,1);assert.equal(r[0].status,"unexpected redirect (HTTP 302)");assert.equal(r[1].status,"source requests stopped")});
test("request exceptions are classified without exposing raw errors",async()=>{const r=await collect([t],async()=>{throw new TypeError("private detail")},()=>now);assert.equal(r[0].status,"source request or response type error");assert.doesNotMatch(render(r,"XSTO",now),/private detail/)});
