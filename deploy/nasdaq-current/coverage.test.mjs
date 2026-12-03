import test from "node:test";
import assert from "node:assert/strict";
import {coverageReport,coverageHtml} from "./coverage.mjs";
const now=Date.parse("2026-12-03T00:45:00Z");
const inventory=[{id:"A",name:"A",mic:"XOSL",priceDate:"2026-12-01"},{id:"B",name:"B",mic:"XHEL"},{id:"C",name:"C",mic:"XHEL",isin:"FI0009000681"},{id:"D",name:"D <x>",mic:"XSTO"},{id:"E",name:"E",mic:"XETR",priceDate:"2026-12-04"}];
test("exact union, overlap, and missing identities",()=>{
 const d=coverageReport(inventory,{Nasdaq:[{listingId:"B"},{listingId:"A"},{listingId:"unknown"}],Euronext:[{listingId:"B"}],Aquis:[{listingId:"B"}]},[{listingId:"D"}],now);
 assert.deepEqual([d.universe,d.baseline,d.additional,d.combined,d.remaining],[5,1,1,2,3]);
 assert.equal(d.byVenue.reduce((n,x)=>n+x.missing,0),3);
 assert.equal(d.byVenue.reduce((n,x)=>n+x.missingMapped,0),2);
 assert.equal(d.sourceCounts[0].exclusive,0);
 assert.match(coverageHtml(d),/D &lt;x&gt;/);
 assert.match(coverageHtml(d),/Combined dated coverage: 2 \/ 5/);
});
test("duplicate IDs fail closed",()=>assert.throws(()=>coverageReport([...inventory,inventory[0]],{},[],now)));
test("unavailable current sources are not counted",()=>assert.equal(coverageReport(inventory,{Nasdaq:[],Euronext:[],Aquis:[]},[],now).combined,1));
