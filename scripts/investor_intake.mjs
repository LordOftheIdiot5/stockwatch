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


// Offline planner only. No CLI, network, notification or task registration.
// A checkpoint records simulated attempts, never successful collection.
const time = value => {
  if (typeof value!=="string" || !/^[1-9]\d{3}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(value)
      || !Number.isFinite(Date.parse(value)) || new Date(value).toISOString()!==value.slice(0,-1)+".000Z")
    throw Error("invalid_review_time");
  return Date.parse(value);
};
const slot = v => Number.isSafeInteger(v) && v>=1 && v<=100;
const groupId = v => typeof v==="string" && /^INV(?!000)\d{3}$/.test(v);
const providerId = v => typeof v==="string" && /^source-[1-9]\d{0,12}$/.test(v);
const routePattern = /^INV(?!000)\d{3}\/holder-[1-9]\d{0,12}\/(issuer-[1-9]\d{0,12}|holder-feed)\/source-[1-9]\d{0,12}\/(trade|filing)$/;
const validRoute = id => routePattern.test(id) && (!id.includes("/holder-feed/") || id.endsWith("/trade"));
const bindingOf = id => id.slice(id.indexOf("/")+1);
const reviewKeys = ["investorId","holderId","issuerId","sourceId","channel","reviewed",
  "privateReview","validFrom","validUntil","firstDue","retryAt"];
const providerKeys = ["sourceId","approved","pausedUntil","perMinute","tradeSeconds","filingSeconds"];

/** Supply roster IDs only, independently approved route bindings and trusted source policies.
 * firstDue is the earliest publication check. Rights use [validFrom,validUntil).
 * Pass the returned checkpoint to the next poll. A null checkpoint explicitly starts
 * a new simulation. A clock reversal or stale checkpoint requires reconciliation.
 * Budgets are rolling UTC minutes. No route runs twice in a minute, so the latest
 * attempt per route also accounts for spent slots when a route leaves the plan.
 * An explicitly reviewed "holder-feed" in the issuer slot plans a trade
 * disclosure check for that holder only. No issuer, security or transaction
 * is inferred. Each downstream candidate still needs separate exact evidence.
 */
export function planInvestorReviews({investorIds,sources,reviews,at,checkpoint,limit}) {
  const now=time(at);
  if (!Array.isArray(investorIds) || !investorIds.length || !investorIds.every(groupId)
      || new Set(investorIds).size!==investorIds.length || !Array.isArray(sources)
      || !Array.isArray(reviews) || !slot(limit)) throw Error("invalid_review_plan");
  const due=[],held=[],upcoming=[],attempts=new Map(),pauses=new Map(),retries=new Map();
  const priorRoutes=new Map();
  const policies=new Map(), spent=new Map(), lastGroup=new Map();
  let used=0;
  if (checkpoint!==null) {
    if (!exact(checkpoint,["at","attempts","pauses","retries"])) throw Error("invalid_checkpoint");
    const previous=time(checkpoint.at);
    if (previous>now || now-previous>86400000) throw Error("stale_checkpoint");
    for (const [name,map] of [["attempts",attempts],["pauses",pauses],["retries",retries]]) {
      const entries=checkpoint[name];
      if (!Array.isArray(entries)) throw Error("invalid_checkpoint");
      for (const pair of entries) {
        if (!Array.isArray(pair) || pair.length!==2) throw Error("invalid_checkpoint");
        const [id,stamp]=pair;
        if (typeof id!=="string" || map.has(id) || !(map===pauses?providerId(id):validRoute(id)))
          throw Error("invalid_checkpoint");
        if (map!==pauses) {
          const binding=bindingOf(id);
          if (priorRoutes.has(binding) && priorRoutes.get(binding)!==id) throw Error("ambiguous_checkpoint");
          priorRoutes.set(binding,id);
        }
        const ms=time(stamp);
        if (map===attempts) {
          if (ms>previous) throw Error("invalid_checkpoint");
          const [group,,,source]=id.split("/");
          lastGroup.set(group,Math.max(lastGroup.get(group)??-Infinity,ms));
          if (now-ms<60000) {used++;spent.set(source,(spent.get(source)??0)+1);}
        }
        if (map===attempts || ms>now) map.set(id,stamp);
      }
    }
  }
  function defer(map,id,stamp) {
    if (stamp!==null && time(stamp)>now && stamp>(map.get(id)??"")) map.set(id,stamp);
  }
  for (const s of sources) {
    if (!exact(s,providerKeys) || !providerId(s.sourceId) || policies.has(s.sourceId) || !slot(s.perMinute)
        || !Number.isInteger(s.tradeSeconds) || s.tradeSeconds<60 || s.tradeSeconds>86400
        || !Number.isInteger(s.filingSeconds) || s.filingSeconds<86400 || s.filingSeconds>366*86400)
      throw Error("invalid_source_policy");
    policies.set(s.sourceId,s);
    defer(pauses,s.sourceId,s.pausedUntil);
  }
  const remaining=new Set(investorIds), routes=new Set(), candidates=[];
  for (const row of reviews) {
    if (!exact(row,reviewKeys) || !investorIds.includes(row.investorId)) throw Error("invalid_review_binding");
    const {investorId,holderId,issuerId,sourceId,channel}=row;
    remaining.delete(investorId);
    const parts=[investorId,holderId,issuerId,sourceId,channel];
    if (!parts.every(x=>typeof x==="string") || !validRoute(parts.join("/"))) {
      held.push({investorId,reason:"unresolved_identity"});
      continue;
    }
    const id=parts.join("/"), binding=bindingOf(id);
    if (routes.has(binding)) throw Error("ambiguous_review_binding");
    routes.add(binding);
    // The review group may change. Quotas, cadence and retry floors belong
    // to the legal vehicle and route, never to the group label.
    const prior=priorRoutes.get(binding);
    if (prior && prior!==id) {
      for (const map of [attempts,retries]) {
        if (map.has(prior)) {
          map.set(id,map.get(prior));
          map.delete(prior);
        }
      }
    }
    defer(retries,id,row.retryAt);
    const policy=policies.get(sourceId);
    const start=time(row.validFrom), end=time(row.validUntil), first=time(row.firstDue);
    let reason;
    if (policy?.approved!==true) reason="source_not_approved";
    else if (row.reviewed!==true || row.privateReview!==true) reason="unreviewed_or_no_rights";
    else if (start>end || now<start || now>=end) reason="outside_rights";
    else if (pauses.has(sourceId)) reason="provider_paused";
    if (reason) {
      held.push({investorId,id,reason});
      continue;
    }
    const last=attempts.has(id)?time(attempts.get(id)):-Infinity;
    const cadence=channel==="trade"?policy.tradeSeconds:policy.filingSeconds;
    const retry=retries.has(id)?time(retries.get(id)):-Infinity;
    const next=Math.max(start,first,retry,last+cadence*1000);
    if (next>=end) held.push({investorId,id,reason:"next_outside_rights"});
    else if (next>now) upcoming.push({investorId,id,at:new Date(next).toISOString().replace(".000Z","Z")});
    else candidates.push({investorId,id,sourceId,channel,last});
  }
  for (const investorId of remaining) held.push({investorId,reason:"no_reviewed_binding"});

  // One turn per eligible group per rolling minute. A faster repeat trade feed cannot
  // displace an unserved filing forever. Trade wins only on an equal history.
  const age=c=>lastGroup.get(c.investorId)??-Infinity;
  candidates.sort((a,b)=>age(a)-age(b) || a.last-b.last || Number(a.channel==="filing")-
    Number(b.channel==="filing") || a.id.localeCompare(b.id));
  const served=new Set([...lastGroup].filter(([,ms])=>now-ms<60000).map(([group])=>group));
  for (const {investorId,id,sourceId,channel} of candidates) {
    const count=spent.get(sourceId)??0;
    if (used>=limit || count>=policies.get(sourceId).perMinute || served.has(investorId)) {
      held.push({investorId,id,reason:served.has(investorId)?"group_turn":"budget"});
      continue;
    }
    due.push({investorId,id,sourceId,channel});
    served.add(investorId);
    attempts.set(id,at);
    spent.set(sourceId,count+1);
    used++;
  }
  return {due,held,upcoming,checkpoint:{at,attempts:[...attempts],pauses:[...pauses],retries:[...retries]},
    collectionAllowed:false,publicationAllowed:false,notificationsAllowed:false};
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
