import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
const read=p=>JSON.parse(fs.readFileSync(new URL('../'+p,import.meta.url),'utf8'));
const source=fs.readFileSync(new URL('../v4.js',import.meta.url),'utf8');
const extract=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a)));
const registry=Function(extract('function referenceCatalogRows(','function screenMetric(')+'\nreturn referenceCatalogRows')();
const quick=Function(extract('function quickMatches(','function wireQuickSearch(')+'\nreturn quickMatches')();
test('500 listing target preserves scanner and existing curated records',()=>{
 const d=read('data/research-expansion.json'),w=read('watchlist.json').tickers.filter(x=>!x.onboarding),// curated rows; admin-added rows carry onboarding
 t=read('data/research-targets.json').targets;
 const selected=registry(d);
 assert.equal(w.length,139);assert.equal(t.length,75);assert.equal(selected.length,287);
 const promoted=t.filter(x=>w.some(y=>y.mic===x.mic&&y.isin===x.isin));assert.equal(promoted.length,1);assert.equal(promoted[0].id,'XOSL:NHY');assert.equal(w.length+t.length-promoted.length+selected.length,500);
 assert.equal(new Set(d.records.map(x=>x.shareClassFIGI)).size,287);
 assert.ok(d.records.every(x=>x.quoteStatus==='not_connected'&&x.sourceObservedAt));
 assert.ok(selected.every(x=>x.unavailable&&x.referenceOnly&&x.close==null));
 const known=[...read('data/registered-source-status.json').figiCandidates,...read('data/research-coverage.json').records.flatMap(x=>[x.currentCandidate,x.lastCandidate]).filter(Boolean)];
 const shares=new Set(known.map(x=>x.shareClassFIGI).filter(Boolean));
 assert.ok(d.records.every(x=>!shares.has(x.shareClassFIGI)));
});
test('all frozen reference identities and observation times match their original source',()=>{
 // The current directory rotates. A historical reference (e.g. AKVA) need
 // not still be listed. Keep the original identity and no-price checks.
 const d=read('data/research-expansion.json');
 assert.equal(d.sourceBlob,'daf91335842dee15fd62810051e2fd152172a251');
 assert.equal(d.sourceGenerated,'2026-11-16T20:17:50Z');
 // Reproduce from the source Git blob in expansion order: select by MIC and
 // FIGI, then append the corresponding venue's checkedAt as sourceObservedAt.
 const fields=['figi','name','ticker','mic','venue','shareClassFIGI','compositeFIGI',
               'securityType','source','quoteStatus','sourceObservedAt'];
 const observed=d.records.map(row=>Object.fromEntries(fields.map(field=>[field,row[field]])));
 assert.equal(createHash('sha256').update(JSON.stringify(observed)).digest('hex'),
              '61484bdadf3e6a1ab45badea5abb6fcd8e104dcba2ab2268d8a4851b9482308b');
});
test('direct search ranks exact symbols and identifiers first',()=>{
 const rows=[{ticker:'AAA.OL',name:'Alpha'},{ticker:'ref:A',symbol:'AAA',name:'Other',referenceOnly:true,figi:'BBG000TEST01'},{ticker:'B',name:'Alpha Beta'}];
 assert.equal(quick(rows,'AAA')[0].ticker,'AAA.OL');
 assert.equal(quick(rows,'Alpha')[0].ticker,'AAA.OL');
 assert.equal(quick(rows,'BBG000TEST01')[0].ticker,'ref:A');
 assert.deepEqual(quick(rows,'  '),[]);
});
