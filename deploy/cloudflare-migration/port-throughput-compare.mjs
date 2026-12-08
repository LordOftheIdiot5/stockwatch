// Explicit operator-only replay. No production writes, credentials or scheduler.
import fs from "node:fs/promises";
import {spawnSync} from "node:child_process";
import {createHash} from "node:crypto";
import {fileURLToPath,pathToFileURL} from "node:url";
import {acquirePortBytes,reviewPortBytes,MAX_BYTES} from "./port-throughput-acquire.mjs";
const ROOT=fileURLToPath(new URL("../../",import.meta.url));
const PYTHON=process.env.PORT_REVIEW_PYTHON||"python";
const SNAPSHOT=new URL("../../data/shipping-ports.json",import.meta.url);
const PY_CODE=`import importlib.util,json,sys
from pathlib import Path
p=Path(sys.argv[1])/"scripts"/"shipping_ports.py"
spec=importlib.util.spec_from_file_location("shipping_ports",p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
raw=sys.stdin.buffer.read(1500001)
if len(raw)>1500000: raise ValueError("response-limit")
d=json.loads(raw)
if not isinstance(d,list) or len(d)!=2 or not isinstance(d[0],dict) or not isinstance(d[1],list) or int(d[0].get("pages",0))!=1: raise ValueError("invalid-payload")
rows=m.valid_rows(d[1])
print(json.dumps([{"code":k,"history":v} for k,v in rows.items() if v],allow_nan=False))
`;
export function compareNormalized(python,js){
  const toMap=series=>{
    if(!Array.isArray(series))throw Error("invalid-normalized-series");
    const out=new Map();
    for(const s of series){
      if(typeof s.code!=="string"||!Array.isArray(s.history))throw Error("invalid-series");
      for(const p of s.history){
        const k=s.code+":"+p.date;
        if(out.has(k)||typeof p.value!=="number"||!Number.isFinite(p.value))throw Error("invalid-normalized-point");
        out.set(k,p.value);
      }
    }
    return out;
  };
  const a=toMap(python),b=toMap(js);
  const missingInJs=[...a.keys()].filter(k=>!b.has(k)).sort();
  const missingInPython=[...b.keys()].filter(k=>!a.has(k)).sort();
  const valueDifferences=[...a].filter(([k,v])=>b.has(k)&&b.get(k)!==v).map(([k])=>k).sort();
  return {pythonObservations:a.size,jsObservations:b.size,missingInJs,missingInPython,valueDifferences,
    exactParity:missingInJs.length===0&&missingInPython.length===0&&valueDifferences.length===0};
}
export function reconstructProjection(snapshot){
  return new TextEncoder().encode(JSON.stringify([{pages:1},snapshot.series.flatMap(s=>s.history.map(p=>({indicator:{id:"IS.SHP.GOOD.TU"},countryiso3code:s.countryCode,date:p.date.slice(0,4),value:p.value})))]));
}
async function boundedFile(path){
  const f=await fs.open(path,"r");
  try{
    if(!(await f.stat()).isFile())throw Error("not-regular-file");
    const buf=Buffer.alloc(MAX_BYTES+1);let n=0;
    while(n<buf.length){const r=await f.read(buf,n,buf.length-n,null);if(!r.bytesRead)break;n+=r.bytesRead;}
    if(!n||n>MAX_BYTES)throw Error("file-size-limit");
    return buf.subarray(0,n);
  }finally{await f.close();}
}
export async function compareResponse(snapshot,bytes){
  const candidate=reviewPortBytes(snapshot,bytes,2026);
  const p=spawnSync(PYTHON,["-B","-c",PY_CODE,ROOT],{input:bytes,encoding:"utf8",timeout:10000,maxBuffer:2*MAX_BYTES,windowsHide:true});
  if(p.error||p.status!==0)throw Error("python-review-failed");
  const parity=compareNormalized(JSON.parse(p.stdout),candidate.normalized);
  return {sha256:createHash("sha256").update(bytes).digest("hex"),responseBytes:bytes.byteLength,...parity,
    changeStatus:candidate.assessment.status,missingBaseline:candidate.assessment.missing.length,
    candidateRevisions:candidate.assessment.revisions.length,candidateAdditions:candidate.assessment.additions.length,
    publicationAllowed:false,storageWrites:0};
}
async function main(args){
  if(!(args.length===1&&["--projection-replay","--live"].includes(args[0]))&&!(args.length===2&&args[0]==="--file"))throw Error("usage: --projection-replay | --file PATH | --live");
  const snapshot=JSON.parse(await fs.readFile(SNAPSHOT,"utf8"));
  const bytes=args[0]==="--projection-replay"?reconstructProjection(snapshot):args[0]==="--file"?await boundedFile(args[1]):await acquirePortBytes(fetch,{checkedAt:"2026-12-08T00:00:00.000Z"}); // pinned to existing Python parity window
  const receipt=await compareResponse(snapshot,bytes);
  console.log(JSON.stringify({scope:args[0]==="--projection-replay"?"reconstructed-projection-not-raw":args[0]==="--file"?"operator-supplied-bytes-provenance-unverified":"single-live-source-response",...receipt},null,2));
  if(!receipt.exactParity||receipt.changeStatus==="retain-last-good")process.exitCode=2;
}
if(process.argv[1]&&pathToFileURL(process.argv[1]).href===import.meta.url)main(process.argv.slice(2)).catch(error=>{
  const allowed=new Set(["invalid-review-budget","unexpected-response","unexpected-content-type","response-limit","missing-response-body","invalid-body","empty-body","review-timeout","invalid-review-bytes","invalid-or-paginated-response","row-limit","conflicting-duplicate","insufficient-coverage","python-review-failed","invalid-baseline","invalid-baseline-contract","invalid-baseline-count"]);
  const category=allowed.has(error?.message)?error.message:error instanceof SyntaxError?"invalid-json":error?.cause?.code==="ENOTFOUND"?"dns-unavailable":error instanceof TypeError?"transport-or-input-error":"unverified-error";
  console.error("PORT_REVIEW_FAILED",JSON.stringify({category,publicationAllowed:false,storageWrites:0}));process.exitCode=2;
});
