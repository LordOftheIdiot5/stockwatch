'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const fail=m=>{throw Error(m)};
const canon=x=>x===null||typeof x==='string'||typeof x==='boolean'||Number.isFinite(x)?x:Array.isArray(x)?x.map(canon):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,canon(x[k])])):fail('canonical');
const bytes=x=>Buffer.from(JSON.stringify(canon(x))),digest=x=>crypto.createHash('sha256').update(bytes(x)).digest('hex');
const held=x=>x?.admissionAuthorized===false&&x?.executionAuthorized===false&&x?.publicationAuthorized===false;
function store(root,trustedKey){
 if(!path.isAbsolute(root)||fs.realpathSync(root)!==root||!fs.lstatSync(root).isDirectory()||fs.readFileSync(path.join(root,'SCRATCH_ONLY'),'utf8')!=='A02-23 scratch admission\n')fail('scratch directory required');
 const file=n=>path.join(root,'generation-'+String(n).padStart(8,'0')+'.json');
 const verify=(e,n,prev)=>{if(!e||e.body?.scope!=='scratch_only'||e.body.generation!==n||e.body.previousDigest!==prev||!held(e.body.state)||e.body.state.generation!==n||!crypto.verify(null,bytes(e.body),trustedKey,Buffer.from(e.signature,'base64')))fail('invalid generation');return e};
 const read=(n,prev)=>{const f=file(n),fd=fs.openSync(f,fs.constants.O_RDONLY|fs.constants.O_NOFOLLOW);try{const s=fs.fstatSync(fd);if(!s.isFile()||s.size>16000000)fail('state bound');return verify(JSON.parse(fs.readFileSync(fd,'utf8')),n,prev)}finally{fs.closeSync(fd)}};
 function recover(witness){if(!witness||!Number.isSafeInteger(witness.generation)||witness.generation<0||!/^[a-f0-9]{64}$/.test(witness.digest))fail('external witness required');let head=null,prev=null,n=0;while(fs.existsSync(file(n))){head=read(n,prev);prev=digest(head);if(n===witness.generation&&prev!==witness.digest)fail('witness mismatch');n++;if(n>10000)fail('generation bound');}if(!head||n<=witness.generation)fail('rollback or missing generation');if(fs.readdirSync(root).some(f=>/^generation-\d{8}\.json$/.test(f)&&Number(f.slice(11,19))>=n))fail('generation gap');return {head,digest:prev,generation:n-1};}
 function append(envelope,witness,{beforeLink,afterLink}={}){const h=recover(witness),next=h.generation+1;verify(envelope,next,h.digest);const tmp=path.join(root,'.pending-'+crypto.randomUUID());let fd;try{fd=fs.openSync(tmp,'wx',0o600);fs.writeFileSync(fd,bytes(envelope));fs.fsyncSync(fd);fs.closeSync(fd);fd=undefined;beforeLink?.();try{fs.linkSync(tmp,file(next))}catch(e){if(e.code==='EEXIST')fail('concurrent generation conflict');throw e}const dir=fs.openSync(root,'r');try{fs.fsyncSync(dir)}finally{fs.closeSync(dir)}afterLink?.();return {generation:next,digest:digest(envelope)};}finally{if(fd!==undefined)fs.closeSync(fd);if(fs.existsSync(tmp))fs.unlinkSync(tmp);}}
 return {recover,append};
}
module.exports={store,bytes,digest};
