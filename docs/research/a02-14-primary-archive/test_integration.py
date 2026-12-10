"""Native exact-base patch integration; no network, no original archive writes."""
import json, tempfile, unittest, sys, types, os, io, contextlib, hashlib
from pathlib import Path
from unittest.mock import patch as mock
from containment import patch, git_blob, hold, held_bytes
HERE=Path(__file__).resolve().parent
BASE=HERE/'inputs'
DATA=HERE/'esef-exact.json'
EXPECTED='b61eb1b4bd265d5d39d4290ae38c65f36cdba462'
PATH='data/fundamentals-esef-v1.json'
def load(path):
    raw=(BASE/Path(path).name).read_bytes(); proposed=patch(path,raw)
    mod=types.ModuleType(Path(path).stem);mod.__file__=str(BASE/Path(path).name)
    exec(compile(proposed,mod.__file__,'exec'),mod.__dict__);return mod

class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw=DATA.read_bytes();assert git_blob(cls.raw)==EXPECTED
        cls.doc=json.loads(cls.raw);assert len(cls.doc['companies'])==96
        print('retained bytes',len(cls.raw),'git',git_blob(cls.raw),'sha256',hashlib.sha256(cls.raw).hexdigest(), 'listings',sum(len(x['listingIds']) for x in cls.doc['companies']),'metrics',sum(len(x['metrics']) for x in cls.doc['companies']),flush=True)
        import containment
        sys.modules['esef_publication_hold']=containment
        cls.builder=load('scripts/build_public_pages_v122.py');cls.pub=load('scripts/esef_public_fundamentals.py')
    def test_exact_data_global_hold(self):
        out=hold(self.doc);self.assertEqual(out['companies'],[]);self.assertEqual(out['coverage'],{'companies':0,'listings':0,'storedIssuers':0,'periodEndYears':{}});self.assertEqual(out['publicationStatus'],'held_pending_primary_verification');self.assertEqual(len(self.doc['companies']),96);self.assertEqual(DATA.read_bytes(),self.raw)
    def test_patched_builder_exact_data(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);root=base/'checkout';p=root/PATH;p.parent.mkdir(parents=True);p.write_bytes(self.raw);(root/'index.html').write_bytes(b'public');out=base/'public'
            result=self.builder.build(root,out,{'files':[PATH,'index.html'],'patterns':[]});self.assertEqual(result['files'],2);self.assertEqual((out/PATH).read_bytes(),held_bytes(self.raw));self.assertEqual(p.read_bytes(),self.raw);self.assertEqual((out/'index.html').read_bytes(),b'public')
            self.assertFalse(any(x.is_dir() and x.name=='docs' for x in out.rglob('*')))
    def test_builder_rejects_malformed_and_never_copies(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);root=base/'checkout';p=root/PATH;p.parent.mkdir(parents=True);p.write_bytes(b'{"companies":[123]}');out=base/'public'
            with self.assertRaises(ValueError):self.builder.build(root,out,{'files':[PATH],'patterns':[]})
            self.assertFalse((out/PATH).exists());self.assertEqual(p.read_bytes(),b'{"companies":[123]}')
    def test_scheduled_publisher_real_rows_simulated_private_state(self):
        rows=[];tracked=set()
        for x in self.doc['companies']:
            tracked.update(x['listingIds']);rows.append({**{k:x[k] for k in ('issuerLei','listingIds','periodStart','periodEnd','currency','metrics')},'sourceFilings':[{'jsonUrl':f['url']+'/report.json','sourceUrl':f['url'],'published':f['published'],'availableDate':f['available']} for f in x['filings']]})
        state={'schemaVersion':1,'asOf':self.doc['asOf'],'profiles':rows};before=json.dumps(state,sort_keys=True)
        bulk=types.SimpleNamespace(load_prior=lambda client:state,numeric=lambda x:float(x),report_url=lambda x:x.startswith('https://filings.xbrl.org/'))
        imports={'boto3':types.SimpleNamespace(client=lambda *a,**k:object()),'botocore':types.ModuleType('botocore'),'botocore.config':types.SimpleNamespace(Config=lambda **k:k),'esef_bulk_fundamentals':bulk,'gleif_isin_lei':types.SimpleNamespace(valid_lei=lambda x:len(x)==20),'private_r2_archive':types.SimpleNamespace(configuration=lambda *a,**k:'synthetic')}
        # Actual publisher project/write/main are executed, external dependencies stubbed; this is not original private state.
        original=self.pub.project(state,tracked,valid_lei=imports['gleif_isin_lei'].valid_lei,report_url=bulk.report_url,numeric=bulk.numeric)
        self.assertEqual(original['coverage']['companies'],96);self.assertEqual(original['coverage']['listings'],98)
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/'public.json';target.write_bytes(self.raw);write=self.pub.write_if_changed
            with mock.dict(sys.modules,imports),mock.dict(os.environ,{'STOCKWATCH_R2_ACCESS_KEY_ID':'stub','STOCKWATCH_R2_SECRET_ACCESS_KEY':'stub'},clear=True),mock.object(self.pub,'inventory_ids',lambda:tracked),mock.object(self.pub,'write_if_changed',lambda doc:write(doc,target)),contextlib.redirect_stdout(io.StringIO()) as log:
                self.pub.main();first=target.read_bytes();self.pub.main();self.assertEqual(target.read_bytes(),first)
            self.assertEqual(json.loads(first),hold(self.doc));self.assertIn('"changed": false',log.getvalue());self.assertEqual(json.dumps(state,sort_keys=True),before);self.assertEqual(DATA.read_bytes(),self.raw)
    def test_empty_lookup_all_98_listings(self):
        out=hold(self.doc);lookup={i:c for c in out['companies'] for i in c['listingIds']};ids=[i for c in self.doc['companies'] for i in c['listingIds']]
        self.assertEqual(len(set(ids)),98);self.assertTrue(all(i not in lookup for i in ids));self.assertEqual(lookup,{})
    def test_patched_source_identity_and_compile(self):
        for path in ('scripts/esef_public_fundamentals.py','scripts/build_public_pages_v122.py'):
            raw=(BASE/Path(path).name).read_bytes();print('source',path,git_blob(raw),'candidate',git_blob(patch(path,raw)),flush=True)
            compile(patch(path,raw),path,'exec')
if __name__=='__main__':unittest.main(verbosity=2)
