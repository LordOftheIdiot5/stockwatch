import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {predictPush} from './cf-m01-push-filter.mjs';
const read=p=>JSON.parse(readFileSync(new URL(p,import.meta.url),'utf8'));
const contract=read('./cf-m01-release-boundary-contract.json');
const receipt=read('./cf-m01-workflow-inventory.json');
const rows=receipt.batchBlobs.flatMap((_,i)=>read('./cf-m01-workflow-inventory/batch-'+i+'.json').rows);
test('inventory complete and unique',()=>{assert.equal(rows.length,138);assert.equal(new Set(rows.map(x=>x.path)).size,138)});
test('exact stage path projection matches only Scan and Pages for main',()=>{
 const paths=contract.entries.map(x=>x.path);
 const actual=rows.filter(x=>x.events.includes('push')).map(x=>({path:x.path,count:predictPush(x.triggerHeader,'main',paths).length})).filter(x=>x.count);
 assert.deepEqual(actual,receipt.mainPushMatches);
 assert.equal(actual.length,2);
});
test('nonproduction branch does not match the 28 reviewed push headers',()=>{
 const paths=contract.entries.map(x=>x.path);
 for(const row of rows)if(row.events.includes('push'))assert.equal(predictPush(row.triggerHeader,'research/cf-m01-isolated-finance-staging',paths).length,0);
});
test('filter semantics and unsupported forms',()=>{
 const h="on:\n  push:\n    branches: [main]\n    paths:\n      - 'scripts/**'\n      - '!scripts/a.py'";
 assert.deepEqual(predictPush(h,'main',['scripts/a.py','scripts/b.py']),['scripts/b.py']);
 assert.throws(()=>predictPush(h,'main',[]),/unknown_diff/);
 assert.throws(()=>predictPush(h.replace('scripts/**','scripts/[a-z].py'),'main',['scripts/a.py']),/unsupported_path_pattern/);
});
