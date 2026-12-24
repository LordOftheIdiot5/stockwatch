import cohort from "./lseg-nordic-targets.json" with {type:"json"};
import test from "node:test";
import assert from "node:assert/strict";
import {validateTradecho,tradechoHtml,readTradecho} from "./tradecho.mjs";
import {coverageReport} from "./coverage.mjs";
const now=Date.parse("2026-12-04T22:00:00Z");
const inv=[{id:"a",mic:"XSTO",name:"Test <x>"}],targets=[{listingId:"a",mic:"XSTO",isin:"SE0000106270",currency:"SEK"}];
const row={listingId:"a",isin:"SE0000106270",mic:"XSTO",currency:"SEK",price:"123.45",date:"2026-12-04",tradeTime:"2026-12-04T16:00:00+00:00",publicationTime:"2026-12-04T16:00:01+00:00",executionMic:"SINT",publicationMic:"ECEU",kind:"observed_si_reported_trade",officialClose:false};
const doc={schemaVersion:1,source:"TRADEcho",sourceUrl:"https://dmd.lseg.com/",scope:"free_informational_current_display",checkedAt:new Date(now).toISOString(),date:row.date,rows:[row]};
test("exact identity and execution provenance",()=>{const r=validateTradecho(doc,inv,targets,now,["a"]);assert.equal(r.length,1);assert.match(tradechoHtml(r),/Test &lt;x&gt;/);assert.match(tradechoHtml(r),/not official close/);assert.equal(coverageReport(inv,{TRADEcho:r},targets,now).combined,1)});
test("reject bad identity, primary execution, stale or duplicate",()=>{for(const x of [{...row,isin:"GB0007980591"},{...row,executionMic:"XSTO"},{...row,officialClose:true}])assert.equal(validateTradecho({...doc,rows:[x]},inv,targets,now,["a"]).length,0);assert.equal(validateTradecho(doc,inv,targets,now+5*86400000,["a"]).length,0);assert.equal(validateTradecho(doc,inv,[],now,["a"]).length,0);assert.equal(validateTradecho(doc,inv,targets,now,[]).length,0)});

test("retained original date is not promoted or extended",()=>{const later=now+86400000;assert.equal(validateTradecho({...doc,date:"2026-12-05",checkedAt:new Date(later).toISOString()},inv,targets,later,["a"]).length,1);assert.equal(validateTradecho({...doc,date:"2026-12-03"},inv,targets,now,["a"]).length,0);assert.equal(validateTradecho({...doc,date:"2026-12-09",checkedAt:new Date(now+5*86400000).toISOString()},inv,targets,now+5*86400000,["a"]).length,0)});

test("reviewed stable cohort stays bounded and excludes withheld Nordea listing",()=>{const ids=cohort.listingIds;assert.equal(cohort.schemaVersion,1);assert.ok(ids.length>=19&&ids.length<=30);assert.equal(new Set(ids).size,ids.length);assert.ok(ids.every(id=>/^(ref|registry):(XCSE|XHEL|XSTO):/.test(id)));assert.ok(!ids.includes("ref:XHEL:NDA FI"));for(const id of ["ref:XCSE:CARL B","ref:XCSE:NSIS B","registry:XCSE:BBG000BQLJC1","registry:XCSE:BBG000BSFVW5","registry:XCSE:BBG000FX2HV6","registry:XCSE:BBG000R59D46","registry:XCSE:BBG00J3LJP75","registry:XHEL:BBG000BR6NM6","registry:XHEL:BBG000H8LKZ7","registry:XHEL:BBG00ZKTRNY9","registry:XSTO:BBG000BM0LT0","registry:XSTO:BBG000DQ7TV2","registry:XSTO:BBG00B2GTWX9","registry:XSTO:BBG00F5R5G37"])assert.ok(ids.includes(id));});
