import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync,readdirSync} from "node:fs";
import {join} from "node:path";
import {Miniflare,convertV4MiniflareOptions} from "miniflare";
import {inspectPortArchive} from "./port-throughput-r2.mjs";
import {FIRST} from "./port-throughput-first-promotion.mjs";
import {POINTER_KEY} from "./port-throughput-current.mjs";
const dir=process.env.NORDL_ARCHIVE_DRY_RUN_DIR;
const schema=readFileSync(new URL("port-throughput-d1-fixture.sql",import.meta.url),"utf8");
const s=JSON.parse(readFileSync(new URL("./port-throughput-accepted-fixture.json",import.meta.url),"utf8"));
const caller=`export default {async fetch(request,env){const p=new URL(request.url).pathname;if(p==="/read")return Response.json(await env.READER.readPortProjection());if(p==="/attempt-write"){try{await env.READER.promoteFirstPortPointer();return Response.json({denied:false});}catch{return Response.json({denied:true});}}if(p==="/attempt-check"){try{await env.READER.runFirstPortSourceCheck();return Response.json({denied:false});}catch{return Response.json({denied:true});}}if(p==="/attempt-collect"){try{await env.READER.runPortCanaryOnce();return Response.json({denied:false});}catch{return Response.json({denied:true});}}return env.READER.fetch(request);}}`;
test("named service binding restricts privileges, validates exact private selection and leaves storage immutable",async()=>{
 assert.ok(dir);
 const scripts=readdirSync(dir).filter(x=>/\.(m?js)$/.test(x));assert.equal(scripts.length,1);
 for(const enabled of [false,true]){
 const mf=new Miniflare(convertV4MiniflareOptions({workers:[
 {name:"caller",modules:true,script:caller,compatibilityDate:"2026-11-20",serviceBindings:{READER:{name:"archive",entrypoint:"PortResearchReader"}}},
 {name:"archive",modulesRoot:dir,modules:[{type:"ESModule",path:join(dir,scripts[0]),contents:readFileSync(join(dir,scripts[0]),"utf8")}],compatibilityDate:"2026-11-20",compatibilityFlags:["nodejs_compat"],bindings:{PORT_CANARY_ENABLED:"0",PORT_FIRST_POINTER_ENABLED:"0",PORT_RESEARCH_READ_ENABLED:enabled?"1":"0"},r2Buckets:{ARCHIVE:"isolated-read-r2"},d1Databases:{INDEX:"isolated-read-d1"}}
 ]}));
 try{
 const call=async p=>{const r=await mf.dispatchFetch("http://localhost"+p);assert.equal(r.status,200);return r.json();};
 const db=await mf.getD1Database("INDEX","archive"),bucket=await mf.getR2Bucket("ARCHIVE","archive");
 assert.equal((await mf.dispatchFetch("http://localhost/anything")).status,404);
 for(const path of ["/attempt-write","/attempt-collect","/attempt-check"])assert.equal((await call(path)).denied,true);
 assert.equal((await call("/read")).status,enabled?"unavailable":"disabled");
 if(!enabled)continue;
 for(const sql of schema.replace(/^--.*$/gm,"").split(/;\s*(?=CREATE |$)/).map(s=>s.trim()).filter(Boolean))await db.prepare(sql).run();
 const rows=s.series.flatMap(x=>x.history.map(p=>({indicator:{id:"IS.SHP.GOOD.TU"},countryiso3code:x.countryCode,date:p.date.slice(0,4),value:p.value})));
 const c=await inspectPortArchive(s,new TextEncoder().encode(JSON.stringify([{pages:1},rows])),FIRST.indexedAt);
 assert.equal(c.contentSha256,FIRST.contentSha);
 await bucket.put(c.objectKey,c.bytes);
 // Isolated index row uses actual recorded production metadata; no live provider claim.
 await db.prepare("INSERT INTO nordl_port_archive_versions_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?)").bind(FIRST.contentSha,c.objectKey,c.plan.index.dataset,9615,225,15,"2024-12-31",FIRST.indexedAt,FIRST.responseSha,c.plan.index.sourceUrl,c.plan.index.license).run();
 const p={schemaVersion:1,dataset:"worldbank-port-traffic",generation:1,contentSha:FIRST.contentSha,previousSha:null,approvedAt:"2026-12-09T03:02:09.288Z"};
 await bucket.put(POINTER_KEY,JSON.stringify(p));
 const before=(await bucket.list()).objects.map(o=>[o.key,o.etag]).sort();
 const r=await call("/read");assert.equal(r.status,"verified");assert.equal(r.data.source.observations,225);assert.equal(r.data.source.series,15);assert.equal(r.data.source.lastSuccessAt,FIRST.indexedAt);assert.deepEqual(Object.keys(r).sort(),["data","providerRequests","scope","status","storageWrites"]);assert.equal(r.storageWrites,0);
 assert.deepEqual((await bucket.list()).objects.map(o=>[o.key,o.etag]).sort(),before);
 assert.equal((await db.prepare("SELECT COUNT(*) AS n FROM nordl_port_archive_versions_v2").first()).n,1);
 await bucket.put(POINTER_KEY,JSON.stringify({...p,approvedAt:"2026-12-09T03:03:00.000Z"}));assert.equal((await call("/read")).status,"unavailable");
 console.log("CF_PORT_NAMED_READER "+JSON.stringify({observations:225,series:15,writeMethodsDenied:true,rawIndexExposed:false,productionWrites:0,providerRequests:0}));
 }finally{await mf.dispose();}
 }
});
