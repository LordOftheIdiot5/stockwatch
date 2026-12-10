import test from 'node:test';
import assert from 'node:assert/strict';
import {balanceSheetRatios} from '../scripts/shared-sec-balance-ratios.mjs';
const cik='0000000001',last='2026-12-09T00:00:00Z',end='2025-12-31',old='0000000001-26-000001',recent='0000000001-26-000002';
function row(tag,value,patch={}){
 const r={cik,taxonomy:'us-gaap',tag,unit:'USD',start:tag==='Revenues'?'2025-01-01':null,end,filed:'2026-03-01',accession:old,form:'10-K',value,...patch};
 return {...r,id:'sec:'+cik+':us-gaap:'+ [r.tag,r.unit,r.start??'',r.end,r.accession].join('|'),sourceUrl:'https://www.sec.gov/Archives/edgar/data/1/'+r.accession.replaceAll('-','')+'/'+r.accession+'-index.htm'};
}
const snap=observations=>({schemaVersion:1,cik,taxonomy:'us-gaap',lastSuccess:last,lastAttempt:last,collectionStatus:'ok',sourceUrl:'https://www.sec.gov/search-filings/edgar-application-programming-interfaces',observations});
const base=()=>[row('Revenues',100),row('Assets',200),row('Liabilities',120),row('StockholdersEquity',80)];
const run=(r=base(),asOf='2026-12-09')=>balanceSheetRatios(snap(r),{asOf}).periods;
const l='reportedLiabilitiesToAssets',e='reportedStockholdersEquityToAssets';
const later={filed:'2026-04-01',accession:recent};
test('complete same-filing ratios',()=>{const p=run()[0];assert.equal(p.latest.ratios[l].basisPoints,'6000');assert.equal(p.latest.ratios[e].basisPoints,'4000');assert.equal(p.earlierComplete[l],null)});
test('later flow filing does not displace earlier balance filing',()=>{const p=run([...base(),row('Revenues',110,later)])[0];assert.equal(p.annualFlowAccession,recent);assert.equal(p.latest.accession,old);assert.equal(p.latest.ratios[l].basisPoints,'6000')});
test('latest incomplete balance filing never filled',()=>{const p=run([...base(),row('Assets',220,later)])[0];assert.equal(p.latest.ratios[l].basisPoints,null);assert.equal(p.earlierComplete[l].basisPoints,'6000');assert.equal(p.earlierComplete[l].accession,old)});
test('latest complete filing takes precedence',()=>{const p=run([...base(),row('Assets',240,later),row('Liabilities',120,later)])[0];assert.equal(p.latest.ratios[l].basisPoints,'5000');assert.equal(p.earlierComplete[l],null)});
test('no combining facts across accessions',()=>{const p=run([row('Revenues',100),row('Assets',200),row('Liabilities',120,later)])[0];assert.equal(p.latest.ratios[l].basisPoints,null);assert.equal(p.earlierComplete[l],null)});
test('same-day competing accessions withheld',()=>{const p=run([...base(),row('Assets',220,{accession:recent})])[0];assert.equal(p.latest.ratios[l].reason,'ambiguous-filing')});
test('future balance facts excluded',()=>{const p=run([...base(),row('Assets',220,later)],'2026-03-01')[0];assert.equal(p.latest.accession,old);assert.equal(p.earlierComplete[l],null)});
test('quarterly balance excluded',()=>{const p=run([...base(),row('Assets',220,{...later,form:'10-Q'})])[0];assert.equal(p.latest.accession,old)});
test('negative stockholders equity preserved',()=>assert.equal(run(base().map(r=>r.tag==='StockholdersEquity'?{...r,value:-20}:r))[0].latest.ratios[e].basisPoints,'-1000'));
test('negative liabilities withheld',()=>assert.equal(run(base().map(r=>r.tag==='Liabilities'?{...r,value:-1}:r))[0].latest.ratios[l].reason,'negative-liabilities-review'));
test('zero assets withheld',()=>assert.equal(run(base().map(r=>r.tag==='Assets'?{...r,value:0}:r))[0].latest.ratios[l].reason,'nonpositive-assets'));
test('fractional value not rounded',()=>assert.equal(run(base().map(r=>r.tag==='Liabilities'?{...r,value:0.5}:r))[0].latest.ratios[l].reason,'unsupported-integer-precision'));
test('same accession inconsistent forms rejected at snapshot boundary',()=>assert.throws(()=>run(base().map(r=>r.tag==='Liabilities'?{...r,form:'10-K/A'}:r)),/invalid_accession_metadata_conflict/));
test('forged or duplicate fact fails before selection',()=>assert.throws(()=>run([...base(),base()[0]]),/duplicate/));
test('no annual flow anchor no balance result',()=>assert.equal(run(base().slice(1)).length,0));
test('no retained balance filing explicit',()=>assert.equal(run(base().slice(0,1))[0].latest.ratios[l].reason,'no-retained-balance-filing'));
