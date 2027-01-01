import test from "node:test";
import {createHash} from "node:crypto";
import assert from "node:assert/strict";
import {readFileSync,writeFileSync,mkdirSync,mkdtempSync,rmSync} from "node:fs";
import {join} from "node:path";
import {tmpdir} from "node:os";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import {prepareInvestorIntake,planInvestorReviews} from "../scripts/investor_intake.mjs";
import {validatePublicSnapshot} from "../sw2/investor-model.mjs";

const cli=fileURLToPath(new URL("../scripts/investor_intake.mjs",import.meta.url));
const directory=JSON.parse(readFileSync(new URL("../data/investors-public-v1.json",import.meta.url),"utf8"));
const registry={version:1,investors:directory.investors.map(r=>({...r,status:"unverified",
  collection_enabled:false,vehicle_candidates:[]}))};
const size=registry.investors.length;
const nextId=n=>"INV"+String(size+n).padStart(3,"0");
const digest=rows=>createHash("sha256").update(JSON.stringify(rows.map(r=>[r.id,r.name,r.country]))).digest("hex");
// Never reuse an approved group's name or mistake it for the new private vehicle.
const key=s=>s.normalize("NFKD").toLowerCase().replaceAll("ø","o").replaceAll("æ","ae").replace(/[^\p{L}\p{N}]/gu,"");
const names=new Set(registry.investors.map(r=>key(r.name)));
function fixture(label){
  let n=size+1;
  while(names.has(key(label+" "+n)))n++;
  return label+" "+n;
}
const vehicle=fixture("Private Example");
const entry={name:fixture("Fixture Group"),country:"SE",vehicle_candidates:[vehicle]};
const other={name:fixture("Example Two"),country:"NO",vehicle_candidates:[]};

test("append stable disabled rows, retain original identities, emit private review queue only",async()=>{
  const before=structuredClone(registry);
  const result=await prepareInvestorIntake(registry,[entry]);
  assert.deepEqual(result,await prepareInvestorIntake(registry,[entry]));
  assert.deepEqual(registry,before);
  assert.deepEqual(result.registry.investors.slice(0,size),before.investors);
  assert.equal(result.registry.investors.length,size+1);
  assert.equal(digest(result.registry.investors.slice(0,30)),"51f55d5947ff44d199f7aa53697b121108fe767eadee3f3be97b61fc98cd8cd9");
  assert.deepEqual(result.registry.investors[size],{id:nextId(1),...entry,status:"unverified",collection_enabled:false});
  assert.deepEqual(result.reviewQueue,[{investorId:nextId(1),status:"pending",identity:"unverified",rights:"unverified"}]);
  assert.equal(result.publicationAllowed,false);
  assert.equal(result.collectionAllowed,false);
  assert.deepEqual(result.projection.observations,[]);
  assert.equal(result.projection.generatedAt,null);
  const expected=[...directory.investors,{id:nextId(1),name:entry.name,country:entry.country}];
  assert.deepEqual(result.projection.investors,expected);
  assert.equal(result.projectionDigest,digest(expected));
  assert.ok(!JSON.stringify(result.projection).includes(JSON.stringify(vehicle)));
  await assert.rejects(validatePublicSnapshot(result.projection),/Unreviewed roster/);
  await assert.rejects(prepareInvestorIntake(result.registry,[entry]));
});

test("multiple groups receive consecutive IDs, never from caller input",async()=>{
  const result=await prepareInvestorIntake(registry,[entry,other]);
  assert.deepEqual(result.reviewQueue.map(r=>r.investorId),[nextId(1),nextId(2)]);
  await assert.rejects(prepareInvestorIntake(registry,[{...entry,id:"INV999"}]));
});

test("hold renamed, reordered, removed or enabled base entries",async()=>{
  for(const fields of [{id:"INV007"},{name:"Renamed"},{status:"verified"},{country:"SE"},{collection_enabled:true}]){
    const base=structuredClone(registry);
    Object.assign(base.investors[0],fields);
    await assert.rejects(prepareInvestorIntake(base,[entry]));
  }
  for(const investors of [registry.investors.slice(0,-1),[...registry.investors].reverse()]){
    await assert.rejects(prepareInvestorIntake({version:1,investors},[entry]));
  }
});

test("hold collisions across accents, groups and candidate vehicles",async()=>{
  for(const extra of [{name:"NORGES-bank"},{name:"Kjell Inge Rokke"},{name:entry.name},
    {name:vehicle},{vehicle_candidates:[vehicle.toUpperCase()]},
    {vehicle_candidates:["Norges Bank"]},{vehicle_candidates:["name","Name"]}]){
    await assert.rejects(prepareInvestorIntake(registry,[entry,{...other,...extra}]));
  }
});

test("reject malformed, oversized or mixed-permission intake",async()=>{
  for(const fields of [{status:"unverified"},{collection_enabled:false},{observations:[]},{name:" "},
    {name:"Fixture\nGroup"},{name:"<script>"},{name:"Fake\u202eGroup"},{country:"UK"},
    {country:["SE"]},{vehicle_candidates:null},{vehicle_candidates:[""]}]){
    await assert.rejects(prepareInvestorIntake(registry,[{...entry,...fields}]));
  }
  await assert.rejects(prepareInvestorIntake(registry,[]));
  await assert.rejects(prepareInvestorIntake(registry,Array.from({length:150},(_,i)=>({...entry,
    name:fixture("Example "+"a".repeat(80)+i),vehicle_candidates:[]}))),/projection_too_large/);
});

test("CLI defaults to nonidentifying output and never leaks malformed input",()=>{
  const invoke=(input,...args)=>spawnSync(process.execPath,[cli,...args],{encoding:"utf8",input});
  const payload=JSON.stringify({registry,additions:[entry]});
  const safe=invoke(payload);
  assert.equal(safe.status,0);
  assert.equal(JSON.parse(safe.stdout).pending,1);
  assert.doesNotMatch(safe.stdout,/Fixture|Private|Norges/);
  assert.equal(JSON.parse(invoke(payload,"--private-json").stdout).registry.investors.length,size+1);
  for(const input of [payload.slice(0,-1),payload.replace('"name":','"name":"hidden","name":')]){
    const held=invoke(input,"--private-json");
    assert.equal(held.status,1);
    assert.equal(held.stdout,"");
    assert.doesNotMatch(held.stderr,/hidden|Fixture|Private|Norges/);
  }
});

test("review-only two-file patch applies to a separate fixture, including a second consecutive append",t=>{
  const temp=mkdtempSync(join(tmpdir(),"invest7-"));
  t.after(()=>rmSync(temp,{recursive:true,force:true}));
  for(const dir of ["scripts","sw2","data"])mkdirSync(join(temp,dir));
  for(const file of ["scripts/investor_intake.mjs","sw2/investor-model.mjs","data/investors-public-v1.json"]){
    writeFileSync(join(temp,file),readFileSync(new URL("../"+file,import.meta.url),"utf8").replaceAll("\r\n","\n"));
  }
  // User profiles can themselves be worktrees; never apply relative to a parent.
  assert.equal(spawnSync("git",["init","-q"],{cwd:temp}).status,0);
  let active=registry;
  for(const row of [entry,other]){
    const proposal=spawnSync(process.execPath,["scripts/investor_intake.mjs","--proposal-diff"],{
      cwd:temp,encoding:"utf8",input:JSON.stringify({registry:active,additions:[row]})});
    assert.equal(proposal.status,0,proposal.stderr);
    const patch=proposal.stdout;
    assert.equal(patch.match(/^diff --git /gm).length,2);
    assert.doesNotMatch(patch,/vehicle_candidates|collection_enabled|reviewQueue/);
    assert.ok(!patch.includes(JSON.stringify(vehicle)));
    const result=spawnSync("git",["apply","-"],{cwd:temp,input:patch,encoding:"utf8"});
    assert.equal(result.status,0,result.stderr);
    const data=JSON.parse(readFileSync(join(temp,"data/investors-public-v1.json"),"utf8"));
    assert.equal(data.investors.length,active.investors.length+1);
    assert.equal(data.investors.at(-1).id,nextId(data.investors.length-size));
    assert.equal(data.investors.at(-1).name,row.name);
    assert.deepEqual(data.observations,[]);
    const verify=spawnSync(process.execPath,["--input-type=module","-e",
      "import {validatePublicSnapshot} from './sw2/investor-model.mjs';"+
      "import {readFileSync} from 'node:fs';await validatePublicSnapshot(JSON.parse(readFileSync('data/investors-public-v1.json')));"
    ],{cwd:temp,encoding:"utf8"});
    assert.equal(verify.status,0,verify.stderr);
    active={version:1,investors:[...active.investors,{...row,id:data.investors.at(-1).id,status:"unverified",collection_enabled:false}]};
  }
});

const stamp=n=>new Date(Date.UTC(2026,2,1,0,n)).toISOString().replace(".000Z","Z");
const route=n=>({investorId:"INV"+String(n).padStart(3,"0"),holderId:"holder-"+n,
  issuerId:"issuer-2",sourceId:"source-1",channel:"trade",reviewed:true,privateReview:true,
  validFrom:stamp(0),validUntil:stamp(7200),firstDue:stamp(0),retryAt:null});
const policy={sourceId:"source-1",approved:true,pausedUntil:null,perMinute:4,
  tradeSeconds:60,filingSeconds:86400};
function rehearsal(count=1) {
  const reviews=Array.from({length:count},(_,index)=>route(index+1));
  return {at:stamp(0),limit:6,checkpoint:null,sources:[{...policy}],reviews,
    investorIds:reviews.map(r=>r.investorId)};
}

test("planner is inert, deterministic and makes progress for 30 groups then 31",()=>{
  const base=rehearsal(30),before=structuredClone(base);
  const initial=planInvestorReviews(base);
  assert.deepEqual(initial,planInvestorReviews({...base,reviews:[...base.reviews].reverse()}));
  assert.deepEqual(base,before);
  assert.equal(initial.due.length,4);
  assert.equal(initial.held.length,26);
  assert.equal(initial.collectionAllowed || initial.publicationAllowed || initial.notificationsAllowed,false);
  const expanded=rehearsal(31);
  const unbound=planInvestorReviews({...expanded,reviews:base.reviews,checkpoint:initial.checkpoint});
  assert.ok(unbound.held.some(h=>h.investorId==="INV031" && h.reason==="no_reviewed_binding"));
  let checkpoint=unbound.checkpoint;
  const seen=initial.due.map(v=>v.investorId);
  for(let i=1;i<=7;i++){
    const copy=structuredClone(checkpoint);
    const next=planInvestorReviews({...expanded,at:stamp(i),checkpoint});
    assert.deepEqual(checkpoint,copy);
    assert.equal(next.due.length,4);
    seen.push(...next.due.map(v=>v.investorId));
    checkpoint=next.checkpoint;
  }
  assert.equal(new Set(seen.slice(0,31)).size,31);
});

test("rolling limits span polls and removed routes, one paused provider cannot block another",()=>{
  const plan=rehearsal(8);
  plan.sources.push({...policy,sourceId:"source-2"});
  for (const r of plan.reviews.slice(4)) r.sourceId="source-2";
  const first=planInvestorReviews(plan);
  assert.equal(first.due.length,6);
  const changed={...plan,checkpoint:first.checkpoint,reviews:plan.reviews.slice(4)};
  assert.equal(planInvestorReviews(changed).due.length,0);
  assert.equal(planInvestorReviews({...changed,at:"2026-03-01T00:00:59Z"}).due.length,0);
  assert.equal(planInvestorReviews({...changed,at:stamp(1)}).due.length,4);
  plan.sources[0].pausedUntil=stamp(5);
  const paused=planInvestorReviews(plan);
  assert.equal(paused.due.length,4);
  assert.ok(paused.due.every(d=>d.sourceId==="source-2"));
  assert.equal(paused.held.filter(h=>h.reason==="provider_paused").length,4);
});

test("provider pause and retry survive restart and never shorten one another",()=>{
  const base=rehearsal();
  const first=planInvestorReviews({...base,sources:[{...policy,pausedUntil:stamp(3)}],
    reviews:[{...route(1),retryAt:stamp(4)}]});
  assert.equal(first.due.length,0);
  const repeat=planInvestorReviews({...base,at:stamp(2),checkpoint:first.checkpoint,
    sources:[{...policy,pausedUntil:stamp(1)}],reviews:[{...route(1),retryAt:stamp(3)}]});
  assert.equal(repeat.held[0].reason,"provider_paused");
  const atPauseEnd=planInvestorReviews({...base,at:stamp(3),checkpoint:repeat.checkpoint});
  assert.equal(atPauseEnd.upcoming[0].at,stamp(4));
  const atRetry=planInvestorReviews({...base,at:stamp(4),checkpoint:atPauseEnd.checkpoint});
  assert.equal(atRetry.due.length,1);
  assert.deepEqual(atRetry.checkpoint.pauses,[]);
  assert.deepEqual(atRetry.checkpoint.retries,[]);
  assert.equal(planInvestorReviews({...base,at:stamp(4),checkpoint:atRetry.checkpoint}).due.length,0);
});

test("trade priority, publication windows and separate periodic cadence",()=>{
  const base=rehearsal();
  base.reviews.push({...route(1),channel:"filing"});
  const first=planInvestorReviews(base);
  assert.deepEqual(first.due.map(r=>r.channel),["trade"]);
  assert.equal(planInvestorReviews({...base,checkpoint:first.checkpoint}).due.length,0);
  const second=planInvestorReviews({...base,at:stamp(1),checkpoint:first.checkpoint});
  assert.deepEqual(second.due.map(r=>r.channel),["filing"]);
  const third=planInvestorReviews({...base,at:stamp(2),checkpoint:second.checkpoint});
  assert.deepEqual(third.due.map(r=>r.channel),["trade"]);
  assert.equal(third.upcoming[0].at,stamp(1441));
  const future=planInvestorReviews({...base,reviews:[{...route(1),firstDue:stamp(120)}]});
  assert.equal(future.upcoming[0].at,stamp(120));
  assert.equal(future.due.length,0);
});

test("planner holds missing, conflicting, expired or unapproved bindings without echoing private text",()=>{
  const base=rehearsal();
  for(const fields of [{holderId:"INV001"},{issuerId:"unknown"},{privateReview:1},{reviewed:false},
    {validFrom:stamp(1)},{validUntil:stamp(0)},{firstDue:stamp(7200)},{holderId:"Private Name"}]){
    const result=planInvestorReviews({...base,reviews:[{...route(1),...fields}]});
    assert.equal(result.due.length,0);
    assert.equal(result.held.length,1);
    assert.doesNotMatch(JSON.stringify(result),/Private Name/);
  }
  for(const sources of [[],[{...policy,approved:1}],[{...policy,approved:false}]]){
    assert.equal(planInvestorReviews({...base,sources}).held[0].reason,"source_not_approved");
  }
  assert.throws(()=>planInvestorReviews({...rehearsal(2),reviews:[route(1),{...route(1),investorId:"INV002"}]}),/ambiguous/);
});

test("stale, missing, reversed and malformed checkpoints and unsafe policies fail closed",()=>{
  const base=rehearsal();
  const {checkpoint}=planInvestorReviews(base);
  for(const patch of [{at:stamp(1441),checkpoint},{at:stamp(-1),checkpoint},{checkpoint:undefined},
    {checkpoint:{...checkpoint,attempts:[...checkpoint.attempts,...checkpoint.attempts]}},
    {checkpoint:{...checkpoint,attempts:[[checkpoint.attempts[0][0],stamp(5)]]}},
    {checkpoint:{...checkpoint,retries:[["wrong",stamp(3)]]}},
    {sources:[policy,policy]},{sources:[{...policy,perMinute:0}]},{sources:[{...policy,tradeSeconds:1}]},
    {sources:[{...policy,pausedUntil:"2026-02-30T00:00:00Z"}]},{limit:101},{limit:true}]){
    assert.throws(()=>planInvestorReviews({...base,...patch}));
  }
});

test("only an explicitly reviewed holder feed can plan a check for a previously unknown issuer",()=>{
  const feed={...route(1),issuerId:"holder-feed"};
  const result=planInvestorReviews({...rehearsal(),reviews:[feed]});
  assert.equal(result.due[0].id,"INV001/holder-1/holder-feed/source-1/trade");
  assert.equal(result.collectionAllowed,false);
  assert.equal(result.candidates,undefined);
  for (const change of [{reviewed:false},{privateReview:false},{channel:"filing"},
                        {issuerId:null},{issuerId:""},{issuerId:"issuer-pending"}]) {
    assert.equal(planInvestorReviews({...rehearsal(),reviews:[{...feed,...change}]}).due.length,0);
  }
});

test("changing investor group cannot reset a holder's cadence or retry floor",()=>{
  for (const issuerId of ["issuer-2","holder-feed"]) {
    const original={...route(1),issuerId};
    const base={...rehearsal(2),sources:[{...policy,tradeSeconds:180}]};
    const first=planInvestorReviews({...base,reviews:[original]});
    const paused=planInvestorReviews({...base,reviews:[{...original,retryAt:stamp(5)}],
      at:stamp(1),checkpoint:first.checkpoint});
    const reassigned={...base,reviews:[{...original,investorId:"INV002"}],at:stamp(2)};
    for (const [checkpoint,minute] of [[first.checkpoint,3],[paused.checkpoint,5]]) {
      const moved=planInvestorReviews({...reassigned,checkpoint});
      assert.equal(moved.due.length,0);
      assert.equal(moved.upcoming[0].at,stamp(minute));
      const resumed=planInvestorReviews({...reassigned,checkpoint:moved.checkpoint,at:stamp(minute)});
      assert.equal(resumed.due[0].investorId,"INV002");
      assert.equal(resumed.checkpoint.attempts.length,1);
    }
  }
});
