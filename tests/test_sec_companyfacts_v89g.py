import copy, json, sys, tempfile, unittest
from datetime import date, datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from sec_companyfacts import parse, build, with_grid_identity
ROOT=Path(__file__).resolve().parents[1]
class SECCompanyFacts(unittest.TestCase):
    def test_as_filed_period_and_units(self):
        row={"start":"2025-01-01","end":"2025-12-31","filed":"2026-02-01","accn":"0000000001-26-000001","form":"10-K","val":123}
        payload={"cik":1,"facts":{"us-gaap":{"Revenues":{"units":{"USD":[row,dict(row,accn="0000000001-26-000002",val=124),dict(row,filed="2027-01-01")],"EUR":[row]}}}}}
        records=parse("0000000001",payload,date(2026,11,19))
        self.assertEqual(len(records),2)
        self.assertEqual({r["value"] for r in records.values()},{123,124})
        self.assertTrue(all(r["unit"]=="USD" and r["start"]=="2025-01-01" for r in records.values()))
    def test_wrong_issuer_rejected(self):
        with self.assertRaisesRegex(ValueError,"cik_mismatch"):parse("0000000001",{"cik":2},date(2026,11,19))


class GridAliasTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.cik='0001996810'
        self.primary='XNYS:GEV'
        self.grid='grid:XNYS:GEV'
        self.files={}
        for path in ('data/us-equity-seed.json','docs/research/grid-equipment-companies-n50.json',
                     'data/grid-listing-expansion-v1.json','data/company-directory-v1.json',
                     'data/onboarding-registry.json','data/sec-companyfacts/0001996810.json',
                     'data/sec-companyfacts/index.json'):
            doc=json.loads((ROOT/path).read_text(encoding='utf-8'))
            self.files[path]=doc
            self.store(path)
        self.index=self.files['data/sec-companyfacts/index.json']
        self.index['issuers'][self.cik]['listingIds']=[self.primary]
        self.store('data/sec-companyfacts/index.json')

    def store(self,path):
        dest=self.root/path
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_text(json.dumps(self.files[path]),encoding='utf-8')

    def resolve(self):
        return with_grid_identity(self.root,self.index)['issuers'][self.cik]['listingIds']

    def test_exact_alias_no_other_changes(self):
        before=copy.deepcopy(self.index)
        updated=with_grid_identity(self.root,self.index)
        self.assertEqual(self.index,before)
        before['issuers'][self.cik]['listingIds'].append(self.grid)
        self.assertEqual(updated,before)
        self.assertEqual(with_grid_identity(self.root,updated),updated)

    def test_duplicate_and_contradictory_records(self):
        for name,key,field in [('data/us-equity-seed.json','records','cik'),
          ('docs/research/grid-equipment-companies-n50.json','records','listingSource'),
          ('data/grid-listing-expansion-v1.json','records','isin'),
          ('data/company-directory-v1.json','companies','mic')]:
            rows=self.files[name][key]
            row=next(r for r in rows if r['id'] in (self.primary,self.grid))
            rows.append(row)
            self.store(name)
            self.assertEqual(self.resolve(),[self.primary])
            rows.pop()
            old=row[field]
            row[field]='unverified'
            self.store(name)
            self.assertEqual(self.resolve(),[self.primary])
            row[field]=old
            self.store(name)
        self.index['issuers']['0000000001']={'listingIds':[self.grid]}
        self.assertEqual(self.resolve(),[self.primary])

    def test_duplicate_isin_on_another_venue(self):
        path="data/grid-listing-expansion-v1.json"
        rows=self.files[path]["records"]
        original=next(r for r in rows if r["id"]==self.grid)
        rows.append(dict(original,id="grid:XNAS:OTHER",mic="XNAS",symbol="OTHER"))
        self.store(path)
        self.assertEqual(self.resolve(),[self.primary])

    def test_issuer_receipts(self):
        for key,value in [('path','elsewhere'),('status','error'),('lastSuccess',None),('records',0)]:
            row=self.index['issuers'][self.cik]
            original=row[key]
            row[key]=value
            self.assertEqual(self.resolve(),[self.primary])
            row[key]=original
        path='data/onboarding-registry.json'
        self.files[path]['signed']=False
        self.store(path)
        self.assertEqual(self.resolve(),[self.primary])

    def test_same_day_alias_repair_no_requests_or_changed_clocks(self):
        now=datetime.fromisoformat(self.index["lastAttempt"].replace("Z","+00:00"))
        def forbidden(*args):
            self.fail("no contact on a second run")
        result=build(root=self.root,now=now,fetch=forbidden,pause=forbidden,agent="offline")
        self.assertEqual(result,with_grid_identity(self.root,self.index))
        self.assertEqual(result['issuers'][self.cik]['listingIds'],[self.primary,self.grid])
        self.assertEqual(json.loads((self.root/'data/sec-companyfacts/index.json').read_text(encoding='utf-8')),result)
        self.assertEqual(build(root=self.root,now=now,fetch=forbidden,pause=forbidden),result)

    def test_changed_accession_withdraws_old_alias(self):
        self.index=with_grid_identity(self.root,self.index)
        path='data/sec-companyfacts/0001996810.json'
        fact=self.files[path]['records']['Assets|USD||2025-12-31|0001996810-26-000015']
        fact['sourceUrl']='https://example.org/other'
        self.store(path)
        self.assertEqual(self.resolve(),[self.primary])
