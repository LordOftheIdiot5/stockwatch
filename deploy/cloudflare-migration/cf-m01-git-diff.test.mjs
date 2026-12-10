import test from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdtempSync,writeFileSync,unlinkSync,chmodSync,symlinkSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {parseRawDiff,readLocalDiff} from './cf-m01-git-diff.mjs';
const z='0'.repeat(40),a='a'.repeat(40),b='b'.repeat(40);
const raw=(line,path)=>Buffer.from(line+'\0'+path+'\0');
test('strict raw addition and deletion',()=>{
 assert.deepEqual(parseRawDiff(raw(`:000000 100644 ${z} ${a} A`,'new.md')),[{path:'new.md',status:'A',oldSha:null,oldMode:null,newSha:a,newMode:'100644'}]);
 assert.equal(parseRawDiff(raw(`:100644 000000 ${a} ${z} D`,'old.md'))[0].newSha,null);
});
test('reject malformed, rename, traversal, control, inconsistent and duplicate records',()=>{
 for(const x of [Buffer.from('truncated'),raw(`:100644 100644 ${a} ${b} R100`,'a'),raw(`:000000 100644 ${z} ${a} A`,'../a'),raw(`:000000 100644 ${z} ${a} A`,'a\nb'),raw(`:000000 100644 ${a} ${b} A`,'a'),raw(`:100644 100644 ${a} ${b} A`,'a'),Buffer.from([0xff]),Buffer.concat([raw(`:000000 100644 ${z} ${a} A`,'a'),raw(`:000000 100644 ${z} ${a} A`,'a')])])assert.throws(()=>parseRawDiff(x));
});
test('actual Git commits: additions, modification, deletion, executable, symlink and rename as delete/add',()=>{
 const cwd=mkdtempSync(join(tmpdir(),'cf-m01-diff-'));
 const git=(...args)=>execFileSync('git',args,{cwd,stdio:['ignore','pipe','pipe']}).toString().trim();
 try{
  git('init','-q','--object-format=sha1');git('config','user.email','test@example.invalid');git('config','user.name','Offline Test');git('config','core.filemode','true');
  for(const p of ['modified','deleted','renamed','mode'])writeFileSync(join(cwd,p),p);
  git('add','.');git('commit','-qm','base');const before=git('rev-parse','HEAD');
  writeFileSync(join(cwd,'modified'),'changed');unlinkSync(join(cwd,'deleted'));git('mv','renamed','renamed-new');chmodSync(join(cwd,'mode'),0o755);writeFileSync(join(cwd,'added'),'new');symlinkSync('added',join(cwd,'link'));
  git('add','-A');git('commit','-qm','candidate');const after=git('rev-parse','HEAD');
  const rows=Object.fromEntries(readLocalDiff(cwd,before,after).map(x=>[x.path,x]));
  assert.deepEqual(Object.keys(rows).sort(),['added','deleted','link','mode','modified','renamed','renamed-new']);
  assert.equal(rows.added.status,'A');assert.equal(rows.deleted.status,'D');assert.equal(rows.modified.status,'M');assert.equal(rows.mode.newMode,'100755');assert.equal(rows.link.newMode,'120000');assert.equal(rows.renamed.status,'D');assert.equal(rows['renamed-new'].status,'A');
  assert.throws(()=>readLocalDiff(cwd,after,before));assert.throws(()=>readLocalDiff(cwd,z,after));assert.throws(()=>readLocalDiff(cwd,before,before));assert.throws(()=>readLocalDiff(cwd,a,after));
 }finally{rmSync(cwd,{recursive:true,force:true});}
});
