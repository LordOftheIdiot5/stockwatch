import test from "node:test";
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
const entry={name:"Fixture Group",country:"SE",vehicle_candidates:["Private Example Ltd"]};

test("append stable disabled rows, retain original identities, emit private review queue only",async()=>{
  const before=structuredClone(registry);
  const result=await prepareInvestorIntake(registry,[entry]);
  assert.deepEqual(result,await prepareInvestorIntake(registry,[entry]));
  assert.deepEqual(registry,before);
  assert.deepEqual(result.registry.investors.slice(0,30),before.investors);
  assert.deepEqual(result.registry.investors[30],{id:"INV031",...entry,status:"unverified",collection_enabled:false});
  assert.deepEqual(result.reviewQueue,[{investorId:"INV031",status:"pending",identity:"unverified",rights:"unverified"}]);
  assert.equal(result.publicationAllowed,false);
  assert.equal(result.collectionAllowed,false);
  assert.deepEqual(result.projection.observations,[]);
  assert.equal(result.projection.generatedAt,null);
  assert.doesNotMatch(JSON.stringify(result.projection),/vehicle|Private Example|collection_enabled/);
  assert.equal(result.projectionDigest,"e3307f044a7b377857c64a24228f6fb4f984210531236a21c1c2daf4e17defc1");
  await assert.rejects(validatePublicSnapshot(result.projection),/Unreviewed roster/);
  await assert.rejects(prepareInvestorIntake(result.registry,[entry]));
});

test("multiple groups receive consecutive IDs, never from caller input",async()=>{
  const other={name:"Another Fixture",country:"NO",vehicle_candidates:[]};
  const result=await prepareInvestorIntake(registry,[entry,other]);
  assert.deepEqual(result.reviewQueue.map(r=>r.investorId),["INV031","INV032"]);
  await assert.rejects(prepareInvestorIntake(registry,[{...entry,id:"INV999"}]));
});

test("hold renamed, reordered, removed or enabled base entries",async()=>{
  for(const fields of [{id:"INV007"},{name:"Renamed"},{status:"verified"},{country:"SE"},{collection_enabled:true}]){
    const base=structuredClone(registry);
    Object.assign(base.investors[0],fields);
    await assert.rejects(prepareInvestorIntake(base,[entry]));
  }
  for(const investors of [registry.investors.slice(0,29),[...registry.investors].reverse()]){
    await assert.rejects(prepareInvestorIntake({version:1,investors},[entry]));
  }
});

test("hold collisions across accents, groups and candidate vehicles",async()=>{
  for(const extra of [{name:"NORGES-bank"},{name:"Kjell Inge Rokke"},{name:"Fixture Group"},
    {name:"Private Example Ltd"},{vehicle_candidates:["PRIVATE EXAMPLE LTD"]},
    {vehicle_candidates:["Norges Bank"]},{vehicle_candidates:["name","Name"]}]){
    await assert.rejects(prepareInvestorIntake(registry,[entry,{...entry,name:"Second Group",vehicle_candidates:[],...extra}]));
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
    name:"Example "+"a".repeat(80)+i,vehicle_candidates:[]}))),/projection_too_large/);
});

test("CLI defaults to nonidentifying output and never leaks malformed input",()=>{
  const invoke=(input,...args)=>spawnSync(process.execPath,[cli,...args],{encoding:"utf8",input});
  const payload=JSON.stringify({registry,additions:[entry]});
  const safe=invoke(payload);
  assert.equal(safe.status,0);
  assert.equal(JSON.parse(safe.stdout).pending,1);
  assert.doesNotMatch(safe.stdout,/Fixture|Private|Norges/);
  assert.equal(JSON.parse(invoke(payload,"--private-json").stdout).registry.investors.length,31);
  for(const input of [payload.slice(0,-1),payload.replace('"name":','"name":"hidden","name":')]){
    const held=invoke(input,"--private-json");
    assert.equal(held.status,1);
    assert.equal(held.stdout,"");
    assert.doesNotMatch(held.stderr,/hidden|Fixture|Private|Norges/);
  }
});

test("review-only two-file patch applies to a separate fixture, including the next 31 to 32 append",t=>{
  const temp=mkdtempSync(join(tmpdir(),"invest7-"));
  t.after(()=>rmSync(temp,{recursive:true,force:true}));
  for(const dir of ["scripts","sw2","data"])mkdirSync(join(temp,dir));
  for(const file of ["scripts/investor_intake.mjs","sw2/investor-model.mjs","data/investors-public-v1.json"]){
    writeFileSync(join(temp,file),readFileSync(new URL("../"+file,import.meta.url),"utf8").replaceAll("\r\n","\n"));
  }
  // User profiles can themselves be worktrees; never apply relative to a parent.
  assert.equal(spawnSync("git",["init","-q"],{cwd:temp}).status,0);
  let active=registry;
  for(const row of [entry,{...entry,name:"Example Two",vehicle_candidates:[]}]){
    const proposal=spawnSync(process.execPath,["scripts/investor_intake.mjs","--proposal-diff"],{
      cwd:temp,encoding:"utf8",input:JSON.stringify({registry:active,additions:[row]})});
    assert.equal(proposal.status,0,proposal.stderr);
    const patch=proposal.stdout;
    assert.equal(patch.match(/^diff --git /gm).length,2);
    assert.doesNotMatch(patch,/vehicle_candidates|Private Example|collection_enabled|reviewQueue/);
    const result=spawnSync("git",["apply","-"],{cwd:temp,input:patch,encoding:"utf8"});
    assert.equal(result.status,0,result.stderr);
    const data=JSON.parse(readFileSync(join(temp,"data/investors-public-v1.json"),"utf8"));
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
