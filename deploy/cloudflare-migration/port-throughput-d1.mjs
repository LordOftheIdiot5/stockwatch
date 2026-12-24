// Isolated fixture only. No current pointer, production binding, schema creation or deletion.
import {inspectPortArchive,acceptPortArchiveFixture} from "./port-throughput-r2.mjs";
const COLS="content_sha,object_key,dataset,byte_count,observations,series,through_date,first_indexed_check,response_sha,source_url,license";
const TABLE="nordl_port_archive_versions_v2";
const stable=["content_sha","object_key","dataset","byte_count","observations","series","through_date","source_url","license"];
function verify(row,expected){
  if(!row||stable.some(k=>row[k]!==expected[k]))throw Error("version-index-mismatch");
  if(typeof row.first_indexed_check!=="string"||!Number.isFinite(Date.parse(row.first_indexed_check))||new Date(row.first_indexed_check).toISOString()!==row.first_indexed_check||typeof row.response_sha!=="string"||! /^[0-9a-f]{64}$/.test(row.response_sha))throw Error("version-index-provenance");
}
export async function acceptPortIndexFixture(bucket,db,snapshot,raw,opts){
  const candidate=await inspectPortArchive(snapshot,raw,opts.checkedAt);
  const archive=await acceptPortArchiveFixture(bucket,snapshot,raw,opts);
  const receipt={scope:"isolated-r2-d1-fixture-only",archive,productionWrites:0,publicPublication:false,fixtureD1InsertAttempts:0,fixtureD1VersionsCreated:0};
  if(!archive.readbackVerified)return {...receipt,indexStatus:"not-indexed"};
  if(!db||typeof db.prepare!=="function")throw Error("fixture-db-required");
  if(archive.objectKey!==candidate.objectKey||archive.contentSha256!==candidate.contentSha256||archive.bytes!==candidate.bytes.byteLength||archive.observations!==candidate.plan.index.observations)throw Error("archive-lineage-mismatch");
  const e={content_sha:archive.contentSha256,object_key:archive.objectKey,dataset:candidate.plan.index.dataset,byte_count:archive.bytes,observations:archive.observations,series:candidate.plan.index.series,through_date:candidate.plan.index.throughDate,first_indexed_check:opts.checkedAt,response_sha:candidate.responseSha256,source_url:candidate.plan.index.sourceUrl,license:candidate.plan.index.license};
  const get=()=>db.prepare("SELECT "+COLS+" FROM "+TABLE+" WHERE content_sha=?").bind(e.content_sha).first();
  const prior=await get();
  if(prior!==null){verify(prior,e);return {...receipt,indexStatus:"already-indexed",indexReadbackVerified:true};}
  const result=await db.prepare("INSERT INTO "+TABLE+" ("+COLS+") VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(content_sha) DO NOTHING").bind(...COLS.split(",").map(k=>e[k])).run();
  const changes=result?.meta?.changes;
  if(result?.success!==true||(changes!==0&&changes!==1))throw Error("version-index-insert-result");
  verify(await get(),e);
  return {...receipt,indexStatus:changes===1?"indexed":"concurrent-indexed",indexReadbackVerified:true,fixtureD1InsertAttempts:1,fixtureD1VersionsCreated:changes};
}
