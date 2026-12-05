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
