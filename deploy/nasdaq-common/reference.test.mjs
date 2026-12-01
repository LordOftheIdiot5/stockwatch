import test from "node:test";
import assert from "node:assert/strict";
import {project,expandedTargets,coverageCounts} from "./reference.mjs";
const t={listingId:"ref:XHEL:NOKIA",symbol:"NOKIA",isin:"FI0009000681",mic:"XHEL",currency:"EUR"};
const row={listingId:"registry:XHEL:BBG00TEST001",isin:"FI0009007132",mic:"XHEL",figi:"BBG00TEST001",currency:"EUR",status:"exact_candidate_join",reviewRequired:true,pricePublicationAllowed:false};
const inv=[{id:row.listingId,figi:row.figi,mic:row.mic,priceStatus:"missing"}];
const exp=[{mic:row.mic,figi:row.figi,ticker:"FORTUM"}];
const doc={schemaVersion:1,group:"nordic",source:"ESMA FIRDS",candidateMatches:1,records:[row],currentStateEstablished:false,publicPublication:false};
test("project minimal targets and preserve fixed",()=>{
 const rows=project(doc,[t],inv,[],exp);
 assert.equal(rows.length,2);
 assert.equal(rows.find(r=>r.listingId===row.listingId).symbol,"FORTUM");
 assert.deepEqual(Object.keys(rows.find(r=>r.listingId===row.listingId)).sort(),["currency","isin","listingId","mic","symbol"]);
});
test("currency and inventory scope",()=>{
 assert.equal(project({...doc,records:[{...row,currency:"USD"}]},[t],inv,[],exp).length,1);
 assert.equal(project(doc,[t],[],[],exp).length,1);
});
test("reject candidate identity or ambiguous mapping",()=>{
 for(const r of [{...row,isin:"FI0009007133"},{...row,pricePublicationAllowed:true},{...row,isin:t.isin}])
   assert.throws(()=>project({...doc,records:[r]},[t],inv,[],exp));
 assert.throws(()=>project(doc,[t],[{...inv[0],isin:t.isin}],[],exp));
});
test("reference failure preserves fixed targets",async()=>{
 const x=await expandedTargets({get:async()=>null},[t],inv,[],exp,Date.now());
 assert.equal(x.status,"fixed_only_reference_unavailable");assert.deepEqual(x.records,[t]);
});

test("count only observed new listing IDs, never target mappings or duplicates",()=>{
 const inventory=[{id:"A",priceDate:"2026-12-01"},{id:"B",priceDate:null},{id:"C",priceDate:null}];
 const rows=[{listingId:"A"},{listingId:"B"},{listingId:"B"},{listingId:"unknown"}];
 assert.deepEqual(coverageCounts(inventory,rows),{universe:3,baselineDated:1,currentNasdaq:2,additional:1,combined:2});
});
test("pricing a registry listing does not remove its reference mapping",()=>{
 const rows=project(doc,[t],[{...inv[0],priceStatus:"scanner"}],[],exp);
 assert.equal(rows.length,2);
});
