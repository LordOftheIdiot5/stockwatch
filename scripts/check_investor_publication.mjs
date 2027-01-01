// Run against the actual isolated website output, never the repository root.
import {readFileSync,existsSync,lstatSync,readdirSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {resolve,join,relative} from 'node:path';
import {validatePublicSnapshot} from '../sw2/investor-model.mjs';
const target=process.argv[2];if(!target)throw Error('provide isolated public artifact directory');
const root=resolve(target);
const checkout=fileURLToPath(new URL('../',import.meta.url));
if(lstatSync(root).isSymbolicLink() || existsSync(join(root,'.git')) || resolve(checkout)===root)
  throw Error('use a separate Pages artifact');
const required=['investors.html','data/investors-public-v1.json','sw2/investor-model.mjs','sw2/investors-v1.mjs','sw2/investors-v1.css'];
for(const f of required)if(!existsSync(join(root,f))||!lstatSync(join(root,f)).isFile())throw Error('missing public investor asset: '+f);
const prohibited=['data/investor-registry.json','worker/investors','database/0009_investor_intelligence.sql','database/0010_investor_collector_state.sql','docs/INVESTOR-INTELLIGENCE-HANDOVER.md','docs/INVESTOR-INTELLIGENCE-PLAN-RECOVERY.md','docs/INVESTOR-INTELLIGENCE-SCHEDULER.md','docs/INVESTORS-CODEX-HANDOVER.md'];
for(const f of prohibited)if(existsSync(join(root,f)))throw Error('private investor path found in public artifact: '+f);
function scan(path){
 for(const entry of readdirSync(path,{withFileTypes:true})){
  const full=join(path,entry.name),rel=relative(root,full);
  if(entry.isSymbolicLink())throw Error('unexpected public artifact symlink: '+rel);
  if(/magna[ _-]*graecia/i.test(entry.name)||/investor[-_]report/i.test(entry.name))throw Error('private report-like artifact: '+rel);
  const pathKey=rel.replaceAll('\\','/');
  if(/investor/i.test(pathKey) && !required.includes(pathKey))throw Error('unapproved investor asset');
  if(entry.isDirectory())scan(full);
 }
}
scan(root);
for (const file of required) {
  if (!readFileSync(join(root,file)).equals(readFileSync(join(checkout,file)))) {
    throw Error('investor asset differs from the reviewed checkout: '+file);
  }
}
const raw=readFileSync(join(root,'data/investors-public-v1.json'),'utf8');
const snapshot=await validatePublicSnapshot(JSON.parse(raw));
// A second observations key could hide records from JSON.parse while
// leaving private data in the bytes served by the website.
if (snapshot.observations.length || raw.replaceAll('\r\n','\n').trim() !== JSON.stringify(snapshot,null,2)) {
  throw Error('expected the reviewed empty directory projection');
}
console.log('Investor public artifact boundary passed: '+snapshot.investors.length+' groups, '+snapshot.observations.length+' published observations. No private investor paths.');
