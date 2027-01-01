// Private review only. Supply {registry, additions} on stdin. No provider,
// file or database writes. --proposal-diff reads only the approved model and public projection. --private-json includes the private candidate rows.
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { countries, rosterDigest, validatePublicSnapshot } from "../sw2/investor-model.mjs";

const exact = (obj,keys) => obj && typeof obj==="object" && !Array.isArray(obj) &&
  Object.keys(obj).length===keys.length && keys.every(k=>Object.hasOwn(obj,k));
const text = v => typeof v==="string" && v.length>0 && v.length<=120 && v===v.trim() &&
  !/[\p{C}\p{Zl}\p{Zp}<>]/u.test(v) && /\p{L}/u.test(v);
const key = s => s.normalize("NFKD").toLowerCase().replaceAll("ø","o").replaceAll("æ","ae")
  .replace(/[^\p{L}\p{N}]/gu,"");
const snapshot = rows => ({schemaVersion:1, generatedAt:null,
  investors:rows.map(({id,name,country})=>({id,name,country})), observations:[]});

export async function prepareInvestorIntake(registry, additions) {
  if (!exact(registry,["version","investors"]) || registry.version!==1 || !Array.isArray(registry.investors) ||
      !Array.isArray(additions) || !additions.length || registry.investors.length+additions.length>999) {
    throw Error("invalid_intake");
  }
  const rows=[], names=new Set(), vehicles=new Set();
  function append(row, existing) {
    const id="INV"+String(rows.length+1).padStart(3,"0");
    const fields=["name","country","vehicle_candidates"];
    if (existing) fields.push("id","status","collection_enabled");
    if (!exact(row,fields) || (existing && (row.id!==id || row.status!=="unverified" || row.collection_enabled!==false)) ||
        !text(row.name) || typeof row.country!=="string" || !Object.hasOwn(countries,row.country) ||
        !Array.isArray(row.vehicle_candidates) || row.vehicle_candidates.length>40 ||
        !row.vehicle_candidates.every(text)) throw Error("invalid_candidate");
    const identity=key(row.name);
    if (names.has(identity) || (!existing && vehicles.has(identity))) throw Error("ambiguous_identity");
    names.add(identity);
    for (const vehicle of row.vehicle_candidates) {
      const k=key(vehicle);
      if (!existing && (names.has(k) || vehicles.has(k))) throw Error("ambiguous_vehicle");
      vehicles.add(k);
    }
    rows.push({id,name:row.name,country:row.country,vehicle_candidates:[...row.vehicle_candidates],
      status:"unverified",collection_enabled:false});
  }
  for(const row of registry.investors) append(row,true);
  const baseLength=rows.length;
  await validatePublicSnapshot(snapshot(rows));
  for(const row of additions) append(row,false);
  const projection=snapshot(rows);
  if (JSON.stringify(projection,null,2).length+1>16000) throw Error("projection_too_large");
  const reviewQueue=rows.slice(baseLength).map(({id})=>({
    investorId:id,status:"pending",identity:"unverified",rights:"unverified"
  }));
  return {registry:{version:1,investors:rows},reviewQueue,projection,projectionDigest:await rosterDigest(projection.investors),
    status:"review_required",publicationAllowed:false,collectionAllowed:false};
}

// Emit a proposed two-file patch only. Never apply it or trust a caller's
// pin, other destination, registry-only field, or observation.
async function proposalDiff(result) {
  const file="data/investors-public-v1.json", model="sw2/investor-model.mjs";
  const read=path=>readFileSync(new URL("../"+path,import.meta.url),"utf8").replaceAll("\r\n","\n");
  const before=read(file), previous=await validatePublicSnapshot(JSON.parse(before));
  const after=JSON.stringify(result.projection,null,2)+"\n";
  const source=read(model);
  const approved=await rosterDigest(previous.investors);
  const old=approved==="51f55d5947ff44d199f7aa53697b121108fe767eadee3f3be97b61fc98cd8cd9"?
    "const projection = original;":'const projection = "'+approved+'";';
  if (before!==JSON.stringify(previous,null,2)+"\n" || source.split("\n"+old+"\n").length!==2 ||
      !source.endsWith("\n")) throw Error("baseline_changed");
  const next='const projection = "'+result.projectionDigest+'";';
  const patch=(name,left,right)=>{
    const a=left.slice(0,-1).split("\n"),b=right.slice(0,-1).split("\n");
    let start=0,end=0;
    while(start<a.length && a[start]===b[start])start++;
    while(end<a.length-start && a[a.length-1-end]===b[b.length-1-end])end++;
    const from=Math.max(0,start-3), tail=Math.max(0,end-3);
    const lines=(arr,prefix)=>arr.map(line=>prefix+line);
    return ["diff --git a/"+name+" b/"+name,"--- a/"+name,"+++ b/"+name,
      "@@ -"+(from+1)+","+(a.length-from-tail)+" +"+(from+1)+","+(b.length-from-tail)+" @@",
      ...lines(a.slice(from,start)," "),...lines(a.slice(start,a.length-end),"-"),
      ...lines(b.slice(start,b.length-end),"+"),...lines(a.slice(a.length-end,a.length-tail)," ")].join("\n")+"\n";
  };
  return patch(file,before,after)+patch(model,source,source.replace(old,next));
}

async function main(args) {
  if(args.length && (args.length!==1 || !["--private-json","--proposal-diff"].includes(args[0]))) throw Error("invalid_option");
  let raw="";
  process.stdin.setEncoding("utf8");
  for await(const chunk of process.stdin) {
    raw+=chunk;
    if(raw.length>512000) throw Error("input_too_large");
  }
  const input=JSON.parse(raw);
  // Reject duplicate keys, including escaped equivalents, before using a registry.
  const compact=raw.replace(/"(?:[^"\\]|\\.)*"|\s+/gu, token=>token.startsWith('"')?JSON.stringify(JSON.parse(token)):"");
  if(compact!==JSON.stringify(input) || !exact(input,["registry","additions"])) throw Error("invalid_envelope");
  const result=await prepareInvestorIntake(input.registry,input.additions);
  if(args[0]==="--proposal-diff"){
    process.stdout.write(await proposalDiff(result));
    return;
  }
  const {registry,projection,reviewQueue,...summary}=result;
  console.log(JSON.stringify(args.length?result:{...summary,count:registry.investors.length,pending:reviewQueue.length}));
}

if (process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  main(process.argv.slice(2)).catch(()=>{console.error("Investor intake held for private review.");process.exitCode=1;});
}
