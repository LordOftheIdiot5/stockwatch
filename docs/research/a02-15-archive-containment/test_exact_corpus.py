"""Native exact ESEF corpus test; reduced manifest, no deployment."""
import hashlib, json, tempfile, unittest, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'lead'))
from esef_publication_hold import held_bytes, PATH, STATUS
from build_public_pages_v122 import build

def git_blob(raw):return hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
class ExactCorpus(unittest.TestCase):
    def test_retained_corpus_and_reduced_manifest(self):
        raw=(ROOT/'esef-exact.json').read_bytes()
        self.assertEqual(git_blob(raw),'b61eb1b4bd265d5d39d4290ae38c65f36cdba462')
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'466f881f5927300612cce17b6f9e4733e16f0967dca3c7831fb7a3e8cc2c6436')
        d=json.loads(raw);self.assertEqual(len(d['companies']),96)
        self.assertEqual(len({i for c in d['companies'] for i in c['listingIds']}),98)
        self.assertEqual(sum(len(c['metrics']) for c in d['companies']),825)
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)/'checkout'; p=root/PATH;p.parent.mkdir(parents=True);p.write_bytes(raw)
            other={'data/fundamentals-sec-v1.json':b'{"fixture":"SEC"}', 'index.html':b'public', 'data/fundamentals.json':b'{"fixture":"other"}'}
            for path,content in other.items():(root/path).write_bytes(content)
            out=Path(t)/'public';result=build(root,out,{'files':[PATH,*other],'patterns':[]})
            held=(out/PATH).read_bytes();h=json.loads(held)
            self.assertEqual(h['companies'],[]);self.assertEqual(h['publicationStatus'],STATUS)
            self.assertEqual(h['coverage'],{'companies':0,'listings':0,'storedIssuers':0,'periodEndYears':{}})
            self.assertEqual(held,held_bytes(raw));self.assertEqual(held_bytes(held),held)
            self.assertEqual(p.read_bytes(),raw);self.assertEqual((ROOT/'esef-exact.json').read_bytes(),raw)
            for path,content in other.items():self.assertEqual((out/path).read_bytes(),content)
            self.assertEqual(result['files'],4)
            print('Exact input:',len(raw),'bytes',git_blob(raw), '96 issuers, 98 listings, 825 amounts; output 0 amounts,',len(held),'bytes',hashlib.sha256(held).hexdigest(),flush=True)
if __name__=='__main__':unittest.main()
