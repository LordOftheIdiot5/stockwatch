import test from "node:test";
import assert from "node:assert/strict";
import {displayHealth} from "./health.mjs";
const now=Date.parse("2026-12-01T14:00:00Z");
const s={checkedAt:"2026-12-01T13:59:30Z"};
test("matching cloud receipt and observations verify refresh",()=>{const r=displayHealth(s,{status:"ok",checkedAt:"2026-12-01T13:59:31Z"},now,265,20);assert.equal(r.cloud,true);assert.equal(r.age,0);assert.equal(r.targetCount,265);});
test("manual snapshot or unmatched old receipt cannot claim cloud refresh",()=>{for(const r of [null,{status:"ok",checkedAt:"2026-12-01T12:00:00Z"},{status:"ok",checkedAt:"2026-12-01T13:59:31Z"}])assert.equal(displayHealth(s,r,now,265,0).cloud,false);assert.equal(displayHealth(s,null,now,265,16).cloud,false);});
test("paused state preserves visible prior observations without raw error",()=>{const r=displayHealth(s,{paused:true,status:"SECRET",checkedAt:"2026-12-01T13:59:31Z"},now,265,16);assert.equal(r.state,"Collector paused");assert.doesNotMatch(JSON.stringify(r),/SECRET/);});
test("expired and future snapshots cannot verify cloud acquisition",()=>{for(const checkedAt of ["2026-11-28T12:00:00Z","2026-12-02T12:00:00Z"]){const r=displayHealth({checkedAt},{status:"ok",checkedAt},now,999,1);assert.equal(r.cloud,false);assert.equal(r.age,null);assert.equal(r.targetCount,null);}});
