// Local read-only Git evidence adapter. Does not grant release authorization.
import {execFileSync} from 'node:child_process';
import {TextDecoder} from 'node:util';
const ZERO='0'.repeat(40);
const oid=x=>typeof x==='string'&&/^[0-9a-f]{40}$/.test(x)&&x!==ZERO;
const pathOk=p=>typeof p==='string'&&p.length>0&&!p.startsWith('/')&&!p.includes('\\')&&!/[\x00-\x1f\x7f]/.test(p)&&p.split('/').every(x=>x!==''&&x!=='.'&&x!=='..');
export function parseRawDiff(bytes){
 const raw=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
 if(raw==='')return [];
 const parts=raw.split('\0');
 if(parts.pop()!==''||parts.length%2!==0)throw Error('incomplete_raw_diff');
 const seen=new Set(),rows=[];
 for(let i=0;i<parts.length;i+=2){
  const m=/^:([0-7]{6}) ([0-7]{6}) ([0-9a-f]{40}) ([0-9a-f]{40}) ([AMDT])$/.exec(parts[i]);
  const path=parts[i+1];
  if(!m||!pathOk(path)||seen.has(path))throw Error('invalid_raw_diff_record');
  const [,oldMode,newMode,oldSha,newSha,status]=m;
  const oldAbsent=oldMode==='000000'&&oldSha===ZERO,newAbsent=newMode==='000000'&&newSha===ZERO;
  if((oldMode==='000000')!==(oldSha===ZERO)||(newMode==='000000')!==(newSha===ZERO)||oldAbsent!==(status==='A')||newAbsent!==(status==='D'))throw Error('inconsistent_raw_diff_record');
  seen.add(path);
  rows.push({path,status,oldSha:oldAbsent?null:oldSha,oldMode:oldAbsent?null:oldMode,newSha:newAbsent?null:newSha,newMode:newAbsent?null:newMode});
 }
 return rows;
}
export function readLocalDiff(cwd,before,after){
 if(!oid(before)||!oid(after)||before===after)throw Error('invalid_commit_ids');
 const run=args=>execFileSync('git',args,{cwd,env:{...process.env,GIT_NO_LAZY_FETCH:'1',GIT_NO_REPLACE_OBJECTS:'1',GIT_TERMINAL_PROMPT:'0',GIT_OPTIONAL_LOCKS:'0'},maxBuffer:16*1024*1024,timeout:15000,stdio:['ignore','pipe','pipe']});
 if(run(['rev-parse','--show-object-format']).toString().trim()!=='sha1')throw Error('unsupported_object_format');
 for(const id of [before,after])if(run(['cat-file','-t',id]).toString().trim()!=='commit')throw Error('not_commit');
 run(['merge-base','--is-ancestor',before,after]);
 return parseRawDiff(run(['diff','--raw','-z','--no-abbrev','--no-renames','--no-ext-diff','--no-textconv',before,after,'--']));
}
