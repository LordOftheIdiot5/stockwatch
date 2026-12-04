import test from "node:test";
import assert from "node:assert/strict";
import {listingScope,scopeRows} from "./listing-scope.mjs";
const url=s=>new URL("https://example.test"+s);
test("only exact listing ID on existing display routes",()=>{
 assert.equal(listingScope(url("/cboe?listing=ref%3AXSTO%3AVOLV.B"),"cboe"),"ref:XSTO:VOLV.B");
 assert.equal(listingScope(url("/coverage-summary-v2?listing=X"),"coverage-summary-v2"),false);
 assert.equal(listingScope(url("/cboe?listing=X&listing=Y"),"cboe"),false);
 assert.equal(listingScope(url("/cboe?listing=%3Cscript%3E"),"cboe"),false);
 assert.equal(listingScope(url("/cboe?other=X"),"cboe"),false);
 assert.equal(listingScope(url("/cboe"),"cboe"),null);
});
test("no partial listing, symbol, or cross-class substitution",()=>{
 const rows=[{listingId:"ref:XSTO:VOLV.A",symbol:"VOLV"},{listingId:"ref:XSTO:VOLV.B",symbol:"VOLV"},{listingId:"VOLV-B.ST"}];
 assert.deepEqual(scopeRows(rows,"ref:XSTO:VOLV.B"),[rows[1]]);
 assert.deepEqual(scopeRows(rows,"VOLV"),[]);
 assert.deepEqual(scopeRows(rows,null),rows);
});
