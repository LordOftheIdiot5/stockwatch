"""Native SQLite acceptance of the existing N04 schema; not a Cloudflare binding test."""
import hashlib, json, pathlib, sqlite3, sys
ROOT = pathlib.Path(__file__).resolve().parents[3]
PINS = {'0001_private_observations.sql':'c00ccb0fc4bd25f537bba9d0b82d7f271f8d2c1a','0002_raw_lineage.sql':'b0ff6b3f699f9d93d90a026d3b6b8c3228d96408','0003_immutable_guards.sql':'b297fbffc4354766c00705ba9c09fc7a25366116'}
def blob(b): return hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()
def sha(b): return hashlib.sha256(b).hexdigest()
db=sqlite3.connect(':memory:')
for p,h in PINS.items():
    b=(ROOT/'docs/nordl-schema'/p).read_bytes(); assert blob(b)==h; db.executescript(b.decode())
a,b=(pathlib.Path(x).read_bytes() for x in sys.argv[1:]); assert blob(a)=='a5da83c0865c087ce484bcf92798161a1422b106'; assert blob(b)=='09079f37136c6933f711eea3ac809480fff0dc8b'
old,new=map(json.loads,(a,b)); by={r['id']:r for r in old['records']}; row=next(r for r in new['records'] if r['newsRecords']!=by[r['id']]['newsRecords']); prior=by[row['id']]
logical=sha(json.dumps(['coverage-news-count',row['id']]).encode())
def packet(r,raw,generated):
    obj=sha(json.dumps([logical,r['newsRecords'],generated]).encode()); rev=sha(('rev:'+obj).encode()); receipt=sha(('receipt:'+rev).encode())
    return ((rev,logical,'scratch-coverage','news-count',row['id'],'newsRecords','count',generated[:10],r['newsRecords'],None,obj,'scratch/rev/'+obj),(receipt,rev,generated,'scratch-policy','scratch/receipt/'+receipt),(receipt,receipt,sha(raw),'scratch/raw/'+sha(raw)))
p1,p2=packet(prior,a,old['generated']),packet(row,b,new['generated'])
ins=('INSERT OR IGNORE INTO nordl_observation_revisions VALUES (?,?,?,?,?,?,?,?,?,?,?,?)','INSERT OR IGNORE INTO nordl_retrieval_receipts VALUES (?,?,?,?,?)','INSERT OR IGNORE INTO nordl_receipt_raw_lineage VALUES (?,?,?,?)')
def insert(p):
    with db:
        for q,r in zip(ins,p): db.execute(q,r)
def counts(): return tuple(db.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in ('nordl_observation_revisions','nordl_retrieval_receipts','nordl_receipt_raw_lineage'))
insert(p1); assert counts()==(1,1,1); print('PASS exact existing schema and first actual retained metadata revision')
insert(p1); assert counts()==(1,1,1); print('PASS identical replay leaves all three tables unchanged')
bad=list(p2[2]); bad[0]='f'*64
try: insert((p2[0],p2[1],bad)); raise AssertionError('expected foreign key failure')
except sqlite3.IntegrityError: pass
assert counts()==(1,1,1); print('PASS failed lineage rolls back revision and receipt atomically')
insert(p2); assert counts()==(2,2,2); print('PASS second actual retained metadata revision preserves prior revision')
bad=list(p1[0]); bad[8]+=1
try: insert((bad,p1[1],p1[2])); raise AssertionError('expected conflict')
except sqlite3.IntegrityError as e: assert 'revision conflict' in str(e)
assert counts()==(2,2,2); print('PASS conflicting same revision ID rejected')
# Diagnose, never modify retained storage: rollback this in-memory probe.
db.execute('UPDATE nordl_observation_revisions SET value=value+1 WHERE revision_id=?',(p1[0][0],)); assert db.execute('SELECT value FROM nordl_observation_revisions WHERE revision_id=?',(p1[0][0],)).fetchone()[0]==p1[0][8]+1; db.rollback()
print('BLOCKER existing insert guards do not prevent direct UPDATE; production immutability requires writer ACL or reviewed schema guard')
print('BLOCKER schema has NOT NULL value and no scoped current-revision CAS pointer; generic archive contract not yet compatible')
print(json.dumps({'sqlite':sqlite3.sqlite_version,'passes':5,'blockers':2,'scope':'in-memory existing schema, actual retained coverage metadata; no D1/R2 service or live mutation'}))
