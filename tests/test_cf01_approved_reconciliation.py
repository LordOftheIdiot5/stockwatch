"""Offline native CF01 reconciliation against the actual parser, queries and schema.
Extract only pinned existing pure functions to avoid importing live credential clients.
"""
import ast,base64,copy,hashlib,io,json,re,sqlite3,subprocess,sys,tempfile,types,unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'scripts'),str(ROOT/'deploy/cloudflare-migration')]
import cf01_approved_reconciliation as M
import schema_guard

def blob(p):
    b=p.read_bytes();return hashlib.sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()
PINS={'scripts/d1_archive_canary_cf01.py':'2e808268d2e19f2d9e2547faf37cebdb4c95c0dc','scripts/nordl-archive-index-cf01.mjs':'57daf33fdffca769cb626ea1a0fad91434ae9d9f','scripts/nordl-archive-index-rehearsal-cf01.mjs':'b7d275fabce61bb51e6b93c1407e7ccc39192742','docs/nordl-schema/0004_archive_verification.sql':'71e5b39cca2d6aedeb0831d866aa2724e14f6764','deploy/cloudflare-migration/schema_guard.py':'138e4e8907ed4a8d740e9f5afe3c09d51eccdabf','deploy/cloudflare-migration/port-throughput-d1-fixture.sql':'8b69b37b7981459c9443107dad24b0cabfb55eb2','deploy/cloudflare-migration/port-source-schema-migration.review.sql':'8037987ad15be5f3df6a488fcd78c6c1e931d5fd'}
for p,h in PINS.items():assert blob(ROOT/p)==h,p

def extract(p,names,ns):
    t=ast.parse((ROOT/p).read_text());nodes=[n for n in t.body if isinstance(n,ast.FunctionDef) and n.name in names or isinstance(n,ast.Assign) and all(isinstance(a,ast.Name) and a.id in names for a in n.targets)]
    assert len(nodes)==len(names);exec(compile(ast.Module(body=nodes,type_ignores=[]),str(ROOT/p),'exec'),ns);return ns
C=extract('scripts/d1_archive_canary_cf01.py',{'RUN','DATA','RUN_COLS','DATA_COLS','SCHEMA_QUERY','compact','q','execute','plan_from_receipt','rows_of','readback'},{'ROOT':ROOT,'base64':base64,'json':json,'re':re,'subprocess':subprocess})
OBS=set('eurostat-roro usda-grain-indices worldbank-port-traffic unctad-connectivity official-energy-macro official-fx-macro entsoe-open twse-taiex tpex-tpex twse-formosa esma-identity'.split())
STAT=set('housing-n77 housing-norway-n77 housing-uk-h93-compact housing-sweden-n79 housing-denmark-n80 housing-netherlands-n85 housing-history-h109 housing-finland-h110 housing-mortgage-h113 housing-mortgage-h114 housing-geography-n77 materials-n77 mineral-facility-summary-n78 mineral-geography-n82'.split())
NOW=datetime(2026,12,11,13,tzinfo=timezone.utc);TARGET_ID='00000000-0000-0000-0000-000000000032';TARGET=hashlib.sha256(TARGET_ID.encode()).hexdigest()
def sha(b):return hashlib.sha256(b).hexdigest()
def node(code,x=None):return subprocess.run(['node','-e',code],input=M.canonical(x) if x is not None else None,capture_output=True,timeout=10,check=True).stdout.decode().strip()
def keys():return json.loads(node("const c=require('node:crypto'),k=c.generateKeyPairSync('ed25519');console.log(JSON.stringify({pub:k.publicKey.export({type:'spki',format:'der'}).toString('base64'),priv:k.privateKey.export({type:'pkcs8',format:'der'}).toString('base64')}))"))
def sign(k,b):return node("const c=require('node:crypto'),x=JSON.parse(require('node:fs').readFileSync(0,'utf8'));console.log(c.sign(null,Buffer.from(x.raw,'base64'),c.createPrivateKey({key:Buffer.from(x.priv,'base64'),type:'pkcs8',format:'der'})).toString('base64'))",{'priv':k['priv'],'raw':base64.b64encode(b).decode()})

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.mk=keys();cls.wk=keys()
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);root=Path(self.tmp.name);self.gitroot=root
        subprocess.run(['git','init','-q',str(root)],check=True);(root/'data').mkdir();(root/'data/source.json').write_text('{"synthetic":true}\n')
        def git(*a):return subprocess.run(['git','-C',str(root),*a],capture_output=True,text=True,check=True).stdout.strip()
        git('add','data/source.json');git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','-qm','scratch source');self.pin={'commit':git('rev-parse','HEAD'),'path':'data/source.json','blob':git('rev-parse','HEAD:data/source.json')}
        self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close);self.db.row_factory=sqlite3.Row;self.db.executescript((ROOT/'docs/nordl-schema/0004_archive_verification.sql').read_text());self.calls=[];self.objects={};self.plans=[];self.entries=[]
        for i in range(3):
            ds=[{'dataset':d,'status':'created','readbackVerified':True,'bytes':100,'records':i+1,**({'sha256':'a'*64} if d in STAT else {})} for d in sorted(OBS|STAT)]
            ds.append({'dataset':'scanner-observations','status':'permission_pending','readbackVerified':False})
            doc={'schemaVersion':1,'scope':'private_archive_verification_metadata','runId':str(100+i),'attempt':'1','revision':self.pin['commit'],'checkedAt':f'2026-12-11T12:0{i}:00+00:00','verifiedObjects':25,'verifiedBytes':2500,'createdObjects':25,'reusedObjects':0,'scannerRetentionStatuses':['permission_pending'],'datasets':ds,'publicPublication':False}
            rr=M.canonical(doc);h=sha(rr);key='archive-verification/v1/2026-12-11/'+h+'.json';self.objects[key]=rr;p=C['plan_from_receipt'](key,rr);self.plans.append(p)
            self.entries.append({'receiptSha':h,'checkedAt':doc['checkedAt'],'revision':doc['revision'],'runId':doc['runId'],'attempt':'1','rowCount':26,'selections':[{'dataset':'housing-n77','partition':'','source':self.pin},{'dataset':'usda-grain-indices','partition':'','source':None}]})
            if i<2:self.db.execute('INSERT INTO '+C['RUN']+' VALUES (?,?,?,?,?,?,?,?,?,?)',p['run']);self.db.executemany('INSERT INTO '+C['DATA']+' VALUES (?,?,?,?,?,?,?,?,?,?)',p['rows'])
        self.anchor=self.plans[1]['sha'];self.w={'scope':'cf01_review_window_v1','targetDigest':TARGET,'anchorReceiptSha':self.anchor,'epoch':'e'*64,'issuedAt':'2026-12-11T12:55:00Z','validUntil':'2026-12-11T13:10:00Z','quiesced':True};self.wraw=M.canonical(self.w);self.ws=sign(self.wk,self.wraw)
        self.m={'scope':'cf01_approved_receipt_review_v1','target':M.TARGET,'targetDigest':TARGET,'witnessDigest':sha(self.wraw),'cutoff':'2026-12-11T13:00:00Z','pageSize':2,'entries':self.entries,'readScope':'scratch_only','publicationAuthorized':False,'mutationAuthorized':False}
    def query(self,queries):
        self.calls.append('query');assert all(q['sql'].startswith('SELECT ') for q in queries);return [{'results':[dict(x) for x in self.db.execute(q['sql'],q.get('params',[]))],'success':True} for q in queries]
    def read(self,key):self.calls.append('get');return self.objects.get(key)
    def bind(self,m):
        self.calls.append('bind');return {'targetDigest':TARGET,'anchor':lambda:self.anchor,'receipt':self.read,'plan':C['plan_from_receipt'],'readback':lambda p:C['readback'](self.query,p),'source':lambda p:M.git_blob(self.gitroot,p)}
    def page(self,m=None,cursor=None,**kw):
        raw=M.canonical(self.m if m is None else m);args={'manifest_key':self.mk['pub'],'manifest_digest':sha(raw),'witness_key':self.wk['pub'],'read_witness':lambda:(self.wraw,self.ws),'cursor_key':b'x'*32,'cursor':cursor,'allowed':OBS|STAT,'bind':self.bind,'clock':lambda:NOW};args.update(kw);return M.reconcile_page(raw,sign(self.mk,raw),**args)
    def test_exact_native_mapping_and_pagination(self):
        p=self.page();self.assertEqual([r['status'] for r in p['rows']],['receipt_index_verified']*2);self.assertFalse(p['complete']);q=self.page(cursor=p['nextCheckpoint']);self.assertEqual(q['rows'][0]['status'],'receipt_index_pending');self.assertTrue(q['complete']);self.assertEqual(q['rows'][0]['datasetRows'],26);self.assertTrue(p['rows'][0]['selections'][0]['sourceGitVerified']);self.assertIsNone(p['rows'][0]['selections'][1]['sourceGitVerified']);self.assertFalse(p['rows'][0]['independentObjectReadback']);self.assertFalse(q['rows'][0]['independentBackupRestore']);self.assertEqual(self.db.execute('SELECT count(*) FROM '+C['RUN']).fetchone()[0],2)
    def test_bad_manifest_and_limits_before_bind(self):
        for change in [{'pageSize':3},{'entries':self.entries*6},{'publicationAuthorized':True},{'mutationAuthorized':True}]:
            with self.assertRaises(ValueError):self.page({**self.m,**change})
        with self.assertRaises(ValueError):self.page(manifest_digest='0'*64)
        with self.assertRaises(ValueError):M.auth(b'a'*65537,'x'*88,self.mk['pub'],sha(b'a'*65537))
        raw=b'{"x":1,"x":1}';self.assertRaises(ValueError,M.auth,raw,sign(self.mk,raw),self.mk['pub'],sha(raw));self.assertEqual(self.calls,[])
    def test_wrong_signature_witness_and_cursor(self):
        with self.assertRaises(ValueError):self.page(manifest_key=self.wk['pub'])
        with self.assertRaises(ValueError):self.page(read_witness=lambda:(self.wraw,'A'*88))
        p=self.page();self.calls.clear();c=copy.deepcopy(p['nextCheckpoint']);c['body']['offset']=1
        with self.assertRaises(ValueError):self.page(cursor=c)
        with self.assertRaises(ValueError):self.page({**self.m,'pageSize':1},cursor=p['nextCheckpoint'])
        self.assertEqual(self.calls,[])
    def test_duplicate_and_restricted_before_bind(self):
        for entries in [[self.entries[0],self.entries[0]],[self.entries[0],{**self.entries[1],'runId':self.entries[0]['runId']}],[{**self.entries[0],'selections':[{'dataset':'sentinel-private','partition':'','source':None}]}],[{**self.entries[0],'selections':[{'dataset':'scanner-observations','partition':'','source':None}]}]]:
            with self.assertRaises(ValueError):self.page({**self.m,'entries':entries})
        self.assertEqual(self.calls,[])
    def test_current_anchor_and_window_rechecked(self):
        p=self.page();self.anchor='0'*64
        with self.assertRaisesRegex(ValueError,'current receipt changed'):self.page(cursor=p['nextCheckpoint'])
        self.anchor=self.w['anchorReceiptSha'];n=[0]
        def read_w():
            n[0]+=1;return (self.wraw,self.ws if n[0]==1 else 'A'*88)
        with self.assertRaises(ValueError):self.page(read_witness=read_w)
        with self.assertRaises(ValueError):self.page(clock=lambda:datetime(2026,12,11,13,11,tzinfo=timezone.utc))
    def test_missing_corrupt_and_transport_unknown(self):
        k=self.plans[0]['run'][5];old=self.objects.pop(k);self.assertEqual(self.page()['rows'][0]['status'],'receipt_missing');self.objects[k]=b'corrupt';self.assertEqual(self.page()['rows'][0]['status'],'integrity_mismatch');self.objects[k]=old
        def bind(m):
            b=self.bind(m)
            def unavailable(k):raise OSError('offline')
            return {**b,'receipt':unavailable}
        p=self.page(bind=bind);self.assertEqual(p['rows'][0]['status'],'unknown');self.assertIsNone(p['rows'][0]['datasetRows'])
    def test_exact_index_mismatch_not_lag(self):
        self.db.execute('UPDATE '+C['DATA']+' SET records=77 WHERE receipt_sha=? AND dataset=?',(self.plans[0]['sha'],'housing-n77'));self.assertEqual(self.page()['rows'][0]['status'],'integrity_mismatch')
        self.db.execute('DELETE FROM '+C['DATA']+' WHERE receipt_sha=?',(self.plans[0]['sha'],));self.assertEqual(self.page()['rows'][0]['status'],'integrity_mismatch')
    def test_source_commit_to_blob_and_typed_counts(self):
        self.assertTrue(M.git_blob(self.gitroot,self.pin));bad={**self.pin,'blob':'f'*40};self.assertFalse(M.git_blob(self.gitroot,bad));e=copy.deepcopy(self.entries[0]);e['selections'][0]['source']=bad;self.assertEqual(self.page({**self.m,'entries':[e]})['rows'][0]['status'],'integrity_mismatch');e=copy.deepcopy(self.entries[0]);e['rowCount']=25;self.assertEqual(self.page({**self.m,'entries':[e]})['rows'][0]['status'],'integrity_mismatch')
    def test_schema_guard_exact_actual_tables(self):
        def state():return schema_guard.classify(self.query([C['q'](C['SCHEMA_QUERY'])])[0]['results'],ROOT)
        self.assertEqual(state(),'legacy');self.db.executescript((ROOT/'deploy/cloudflare-migration/port-throughput-d1-fixture.sql').read_text());self.assertEqual(state(),'expanded');self.db.executescript((ROOT/'deploy/cloudflare-migration/port-source-schema-migration.review.sql').read_text());self.assertEqual(state(),'source-checked');self.db.execute('CREATE TABLE unrelated(a)');self.assertRaises(ValueError,state)
    def test_actual_health_optional_callable_offline(self):
        # Exact added health function, existing actual plan/readback and schema guard;
        # Cloudflare inventory/transport and pointer reader are injected offline.
        def call(a,i,t,body=None):assert i==TARGET_ID and t=='read';return self.query(body['batch'])
        def resolve(*a):self.calls.append('resolve');return 'account',TARGET_ID,'read',{}
        def current(client,now):p=self.plans[1];return p['run'][5],self.objects[p['run'][5]]
        class Client:
            def get_object(_,**kw):return {'Body':io.BytesIO(self.objects[kw['Key']])}
        ns={**C,'datetime':datetime,'timezone':timezone,'fetch':lambda *a:None,'api':call,'resolve_read':resolve,'classify_schema':schema_guard.classify,'read_current':current}
        H=extract('scripts/d1_archive_health_cf01.py',{'reconcile_approved_page'},ns)['reconcile_approved_page'];mod=types.ModuleType('archive_run_receipt_cf01');mod.OBSERVATIONS=OBS;mod.STATISTICS=STAT;bucket=types.ModuleType('private_r2_archive');bucket.BUCKET='scratch'
        def run(m,ok):
            raw=M.canonical(m);return H({},raw,sign(self.mk,raw),owner_approved=ok,read_client_factory=Client,manifest_key=self.mk['pub'],manifest_digest=sha(raw),witness_key=self.wk['pub'],read_witness=lambda:(self.wraw,self.ws),cursor_key=b'x'*32,call=call,clock=lambda:NOW)
        with patch.dict(sys.modules,{'archive_run_receipt_cf01':mod,'private_r2_archive':bucket}):
            with self.assertRaisesRegex(ValueError,'owner scope'):run(self.m,False)
            with self.assertRaisesRegex(ValueError,'live read scope'):run(self.m,True)
            self.assertEqual(self.calls,[]);m=copy.deepcopy(self.m);m['readScope']='owner_authorized_read_only'
            for e in m['entries']:
                for s in e['selections']:s['source']=None
            self.assertEqual([x['status'] for x in run(m,True)['rows']],['receipt_index_verified']*2)
    def test_deadline_fail_closed(self):
        with patch.object(M.time,'monotonic',side_effect=[0,61]):
            with self.assertRaises(TimeoutError):self.page()
        self.assertEqual(self.calls,[])
if __name__=='__main__':unittest.main(verbosity=2)
