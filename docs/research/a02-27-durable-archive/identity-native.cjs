"use strict";
const assert=require("node:assert/strict");
const {guard}=require("../a02-26-operational-admission/identity-guard.cjs");
for(const candidate of [{mic:"MTAA",symbol:"ENI"},{mic:"XMIL",symbol:"ENI"},{mic:"XAMS",symbol:"AF"},{mic:"XPAR",symbol:"AF"}])assert.throws(()=>guard({candidate},{}),/identity overlay admission held/);
assert.throws(()=>guard({candidate:{name:"LanzaTech",isin:"US5128073062"}},{}),/superseded/);
assert.equal(guard({candidate:{name:"Lam Research Corp",mic:"XNAS",symbol:"LRCX",isin:"US5128073062"}},{}),true);
console.log("PASS four alternate venue hold cases, LNZA supersession and legitimate Lam identity (6 assertions)");
