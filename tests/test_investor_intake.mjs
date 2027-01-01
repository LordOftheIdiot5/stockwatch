import test from "node:test";
import {createHash} from "node:crypto";
import assert from "node:assert/strict";
import {readFileSync,writeFileSync,mkdirSync,mkdtempSync,rmSync} from "node:fs";
import {join} from "node:path";
import {tmpdir} from "node:os";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import {prepareInvestorIntake} from "../scripts/investor_intake.mjs";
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
