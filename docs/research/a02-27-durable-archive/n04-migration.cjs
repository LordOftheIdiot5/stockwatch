'use strict';
// Reviewed migration of the existing N04 index, not applied to deployed storage.
// Run as one atomic batch after a verified backup; old numeric rows are copied intact.
const R='nordl_observation_revisions',T='nordl_retrieval_receipts',L='nordl_receipt_raw_lineage',S='nordl_revision_selections';
const legacyR='revision_id,logical_id,source_id,series_id,entity_id,metric,unit,period_end,value,published_at,object_sha256,object_key';
const legacyT='receipt_id,revision_id,retrieved_at,policy_id,receipt_key';
const legacyL='receipt_id,source_receipt_id,raw_sha256,raw_object_key';
const scope='site,dataset,boundary,subject_type,period_start,dimensions_json';
const columns={ [R]:legacyR+',value_state,'+scope,[T]:legacyT,[L]:legacyL,[S]:'receipt_id,logical_id,generation,revision_id,prior_revision_id' };
function guard(table,unique,extra=''){
 const same=columns[table].split(',').map(c=>'r.'+c+' IS NEW.'+c).join(' AND ');
 const collision=unique.map(cs=>'('+cs.map(c=>'r.'+c+' IS NEW.'+c).join(' AND ')+')').join(' OR ');
 return [`CREATE TRIGGER ${table}_insert_guard BEFORE INSERT ON ${table} BEGIN
 SELECT CASE WHEN EXISTS(SELECT 1 FROM ${table} r WHERE ${same}) THEN RAISE(IGNORE) END;
 SELECT CASE WHEN EXISTS(SELECT 1 FROM ${table} r WHERE ${collision}) THEN RAISE(ABORT,'immutable conflict') END;
 ${extra} END`,...['UPDATE','DELETE'].map(op=>`CREATE TRIGGER ${table}_${op.toLowerCase()}_guard BEFORE ${op} ON ${table} BEGIN SELECT RAISE(ABORT,'immutable history'); END`)];
}
const logicalFields='source_id,series_id,entity_id,metric,unit,period_end,'+scope;
const matchLogical=logicalFields.split(',').map(c=>'r.'+c+' IS NEW.'+c).join(' AND ');
const statements=[
 ...[L,T,R].map(t=>`ALTER TABLE ${t} RENAME TO ${t}_n04_previous`),
 ...['nordl_revision_series_period','nordl_revision_logical','nordl_receipt_vintage'].map(i=>'DROP INDEX '+i),
 `CREATE TABLE ${R} (revision_id TEXT PRIMARY KEY CHECK(length(revision_id)=64),logical_id TEXT NOT NULL CHECK(length(logical_id)=64),source_id TEXT NOT NULL,series_id TEXT NOT NULL,entity_id TEXT NOT NULL,metric TEXT NOT NULL,unit TEXT NOT NULL,period_end TEXT NOT NULL,value REAL,published_at TEXT,object_sha256 TEXT NOT NULL UNIQUE CHECK(length(object_sha256)=64),object_key TEXT NOT NULL UNIQUE,value_state TEXT NOT NULL DEFAULT 'present',site TEXT,dataset TEXT,boundary TEXT,subject_type TEXT,period_start TEXT,dimensions_json TEXT,
 CHECK((value_state='present' AND value IS NOT NULL AND typeof(value) IN ('integer','real')) OR (value_state='missing' AND value IS NULL)),
 CHECK((site IS NULL AND dataset IS NULL AND boundary IS NULL AND subject_type IS NULL AND period_start IS NULL AND dimensions_json IS NULL AND value_state='present') OR (site IS NOT NULL AND site IN ('stockwatch','energy','sentinel','nordl-intelligence') AND dataset IS NOT NULL AND boundary IS NOT NULL AND boundary IN ('private','restricted','public_review') AND subject_type IS NOT NULL AND period_start IS NOT NULL AND dimensions_json IS NOT NULL)))`,
 `CREATE INDEX nordl_revision_series_period ON ${R}(source_id,series_id,entity_id,period_end)`,`CREATE INDEX nordl_revision_logical ON ${R}(logical_id)`,
 `CREATE TABLE ${T} (receipt_id TEXT PRIMARY KEY CHECK(length(receipt_id)=64),revision_id TEXT NOT NULL REFERENCES ${R}(revision_id),retrieved_at TEXT NOT NULL,policy_id TEXT NOT NULL,receipt_key TEXT NOT NULL UNIQUE)`,
 `CREATE INDEX nordl_receipt_vintage ON ${T}(revision_id,retrieved_at)`,
 `CREATE TABLE ${L} (receipt_id TEXT PRIMARY KEY REFERENCES ${T}(receipt_id),source_receipt_id TEXT NOT NULL,raw_sha256 TEXT NOT NULL CHECK(length(raw_sha256)=64),raw_object_key TEXT NOT NULL)`,
 ...[[R,legacyR],[T,legacyT],[L,legacyL]].map(([t,c])=>`INSERT INTO ${t} (${c}) SELECT ${c} FROM ${t}_n04_previous`),
 ...[L,T,R].map(t=>`DROP TABLE ${t}_n04_previous`),
 `CREATE TABLE ${S} (receipt_id TEXT PRIMARY KEY REFERENCES ${T}(receipt_id),logical_id TEXT NOT NULL CHECK(length(logical_id)=64),generation INTEGER NOT NULL CHECK(generation>0),revision_id TEXT NOT NULL REFERENCES ${R}(revision_id),prior_revision_id TEXT REFERENCES ${R}(revision_id),UNIQUE(logical_id,generation))`,
 ...guard(R,[['revision_id'],['object_sha256'],['object_key']],`SELECT CASE WHEN EXISTS(SELECT 1 FROM ${R} r WHERE r.logical_id=NEW.logical_id AND (NEW.site IS NOT NULL OR r.site IS NOT NULL) AND NOT (${matchLogical})) THEN RAISE(ABORT,'logical scope conflict') END;`),
 ...guard(T,[['receipt_id'],['receipt_key']]),...guard(L,[['receipt_id']]),
 ...guard(S,[['receipt_id'],['logical_id','generation']],`SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM ${R} r JOIN ${T} t ON t.revision_id=r.revision_id JOIN ${L} l ON l.receipt_id=t.receipt_id WHERE r.revision_id=NEW.revision_id AND r.logical_id=NEW.logical_id AND r.site IS NOT NULL AND t.receipt_id=NEW.receipt_id) THEN RAISE(ABORT,'selection evidence scope') END;
 SELECT CASE WHEN NEW.generation<>COALESCE((SELECT MAX(generation) FROM ${S} WHERE logical_id=NEW.logical_id),0)+1 OR NEW.prior_revision_id IS NOT (SELECT revision_id FROM ${S} WHERE logical_id=NEW.logical_id ORDER BY generation DESC LIMIT 1) THEN RAISE(ABORT,'selection CAS conflict') END;`),
 `CREATE VIEW nordl_current_revisions AS SELECT s.logical_id,s.generation,s.revision_id,s.receipt_id,r.site,r.dataset,r.boundary,r.source_id,r.entity_id,r.value_state,r.value FROM ${S} s JOIN ${R} r ON r.revision_id=s.revision_id WHERE NOT EXISTS(SELECT 1 FROM ${S} newer WHERE newer.logical_id=s.logical_id AND newer.generation>s.generation)`
];
module.exports={statements,columns,R,T,L,S};
