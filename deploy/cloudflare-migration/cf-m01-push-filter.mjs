// Bounded offline model of the reviewed push-filter subset, not the GitHub engine.
function unquote(s){
 if((s.startsWith("'")&&s.endsWith("'"))||(s.startsWith('"')&&s.endsWith('"')))return s.slice(1,-1);
 return s;
}
export function parsePushHeader(header){
 if(typeof header!=='string')throw Error('unknown_header');
 const lines=header.split('\n');let at=lines.indexOf('  push:');
 if(at<0)return null;
 const result={branches:null,paths:null};let field=null;
 for(const line of lines.slice(at+1)){
  if(/^ {2}[^ ]/.test(line))break;
  const m=/^ {4}(branches|paths):(?: \[([^\]]*)\])?$/.exec(line);
  if(m){field=m[1];if(result[field]!==null)throw Error('duplicate_field');result[field]=m[2]===undefined?[]:m[2].split(',').map(x=>unquote(x.trim()));continue;}
  const item=/^ {6}- (.+)$/.exec(line);
  if(item&&field){result[field].push(unquote(item[1]));continue;}
  throw Error('unsupported_push_filter');
 }
 if(result.branches===null||result.branches.length===0||result.branches.some(x=>!/^[A-Za-z0-9._/-]+$/.test(x)))throw Error('unsupported_branch_filter');
 if(result.paths!==null&&(result.paths.length===0||result.paths.every(x=>x.startsWith('!'))))throw Error('invalid_paths');
 if(result.paths)for(const p of result.paths)pattern(p);
 return result;
}
function pattern(p){
 const v=p.startsWith('!')?p.slice(1):p;
 if(!/^[A-Za-z0-9._/*-]+$/.test(v)||v.includes('***')||v.startsWith('/')||v.split('/').some(s=>s===''||s==='.'||s==='..')||(v.includes('**')&&!v.endsWith('/**')))throw Error('unsupported_path_pattern');
 let rx='';for(let i=0;i<v.length;i++){
  if(v[i]==='*'&&v[i+1]==='*'){rx+='.*';i++;}
  else if(v[i]==='*')rx+='[^/]*';
  else rx+=v[i].replace(/[.]/g,'\\$&');
 }
 return new RegExp('^'+rx+'$');
}
export function predictPush(header,branch,paths){
 if(!Array.isArray(paths)||paths.length===0||paths.some(x=>typeof x!=='string'||!x))throw Error('unknown_diff');
 const f=parsePushHeader(header);
 if(!f||!f.branches.includes(branch))return [];
 if(f.paths===null)return [...paths];
 return paths.filter(path=>{
  let included=false;
  for(const rule of f.paths)if(pattern(rule).test(path))included=!rule.startsWith('!');
  return included;
 });
}
