import test from 'node:test';
import assert from 'node:assert/strict';
import {diagnoseRatioInputs} from '../scripts/shared-sec-ratio-inputs.mjs';
const cik='0000000001',last='2026-12-09T00:00:00Z',start='2025-01-01',end='2025-12-31',accession='0000000001-26-000001';
function row(tag,value,patch={}){
 const r={cik,taxonomy:'us-gaap',tag,unit:'USD',start:['Assets','Liabilities','StockholdersEquity'].includes(tag)?null:start,end,filed:'2026-03-01',accession,form:'10-K',value,...patch};
 return {...r,id:'sec:'+cik+':us-gaap:'+ [r.tag,r.unit,r.start??'',r.end,r.accession].join('|'),sourceUrl:'https://www.sec.gov/Archives/edgar/data/1/'+r.accession.replaceAll('-','')+'/'+r.accession+'-index.htm'};
}
const snapshot=observations=>({schemaVersion:1,cik,taxonomy:'us-gaap',lastSuccess:last,lastAttempt:last,collectionStatus:'ok',sourceUrl:'https://www.sec.gov/search-filings/edgar-application-programming-interfaces',observations});
const run=(rows,asOf='2026-12-09')=>diagnoseRatioInputs(snapshot(rows),{asOf});
const base=()=>[row('Revenues',100),row('OperatingIncomeLoss',20),row('Assets',200)];
test('selected and absent inputs separate',()=>{const r=run(base());assert.equal(r.counts.revenue['selected-single'],1);assert.equal(r.counts.capex['not-retained-for-exact-period'],1)});
test('equal aliases not accepted as a ratio',()=>{const r=run([...base(),row('SalesRevenueNet',100)]);assert.equal(r.counts.revenue['multiple-concepts-equal-value'],1);assert.equal(r.unavailableRatioReasons.operatingMargin['ambiguous-concept'],1)});
test('different alias values separate',()=>assert.equal(run([...base(),row('SalesRevenueNet',99)]).counts.revenue['multiple-concepts-different-value'],1));
test('earlier filing candidate not filled',()=>{const r=run([...base(),row('NetIncomeLoss',5,{filed:'2026-02-01',accession:'0000000001-26-000002'})]);assert.equal(r.counts.netIncome['other-retained-annual-filing'],1);assert.equal(r.unavailableRatioReasons.netMargin['missing-concept'],1)});
test('later filing not leaked through cutoff',()=>{const r=run([...base(),row('NetIncomeLoss',5,{filed:'2026-04-01',accession:'0000000001-26-000002'})],'2026-03-01');assert.equal(r.counts.netIncome['not-retained-for-exact-period'],1)});
test('quarterly fact not counted as annual candidate',()=>assert.equal(run([...base(),row('NetIncomeLoss',5,{form:'10-Q',start:'2025-10-01',accession:'0000000001-26-000002'})]).counts.netIncome['not-retained-for-exact-period'],1));
test('other annual-form duration not treated as matching period',()=>assert.equal(run([...base(),row('NetIncomeLoss',5,{start:'2025-10-01'})]).counts.netIncome['incompatible-period'],1));
test('ambiguous annual filing blocks period diagnosis',()=>{const r=run([...base(),row('Revenues',100,{accession:'0000000001-26-000002'})]);assert.equal(r.periodBlocked,1);assert.equal(Object.keys(r.counts).length,0)});
test('unsupported precision not silently rounded',()=>assert.equal(run([...base(),row('NetIncomeLoss',0.5)]).counts.netIncome['selected-unsupported-precision'],1));
test('no eligible annual periods stays empty',()=>{const r=run(base(),'2026-02-01');assert.equal(r.periods,0);assert.deepEqual(r.latest,{})});
test('malformed snapshot rejected before diagnostic',()=>assert.throws(()=>run([...base(),base()[0]]),/duplicate/));
test('no input mutation',()=>{const s=snapshot(base()),before=JSON.stringify(s);diagnoseRatioInputs(s,{asOf:'2026-12-09'});assert.equal(JSON.stringify(s),before)});
