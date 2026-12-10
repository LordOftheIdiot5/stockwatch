import concurrent.futures
import copy
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import adapter as a


class Adapter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Real exact inputs acquired independently; no fixture fallback.
        root=Path(os.environ.get('A02_INPUTS','/tmp/a02-12/inputs'))
        src=Path(os.environ.get('A02_SOURCES','/tmp/a02-09/finance/data/sec-companyfacts'))
        cls.raw=[(root/n).read_bytes() for n in ('briefing.json','performance.json','inventory.json')]
        cls.pins=json.loads((root/'pins.json').read_bytes())
        cls.sources={p.stem:p.read_bytes() for p in src.glob('[0-9]*.json')}
        cls.good=a.review(*cls.raw,cls.sources,cls.pins)
        assert cls.good['decision']=='review_candidate',cls.good

    def check(self,r,decision='hold'):
        self.assertEqual(r['decision'],decision,r.get('reason'))
        self.assertTrue(all(r[k] is False for k in a.AUTH))
        if decision=='hold':self.assertNotIn('briefing',r)
        return r

    def altered(self,n,fn,repin=False):
        raw=self.raw.copy();d=json.loads(raw[n]);fn(d);raw[n]=a.canonical(d);pins=self.pins.copy()
        if repin:
            key=('n48Sha256','packetBlob','inventoryBlob')[n];pins[key]=a.sha(raw[n]) if n==0 else a.blob(raw[n])
        return a.review(*raw,self.sources,pins)

    def test_actual_composition(self):
        r=self.check(self.good,'review_candidate');d=r['briefing'];f=d['daily']['financialIntelligence'];self.assertEqual(f['totals']['records'],33341);self.assertEqual(f['totals']['issuers'],56);self.assertEqual(sum(c['factCount'] for c in f['companies']),105)
        self.assertEqual(d['weekly']['financialIntelligence']['matchedAccessions'],1);self.assertIsNone(d['weekly']['financialIntelligence']['weeklyPerformance'])
        original=json.loads(self.raw[0]);out=copy.deepcopy(d);out.pop('financialReviewEdition');out['daily'].pop('financialIntelligence');out['weekly'].pop('financialIntelligence');self.assertEqual(out,original)

    def test_missing_values_stay_null(self):
        rows={c['ticker']:c for c in self.good['briefing']['daily']['financialIntelligence']['companies']}
        self.assertIsNone(rows['NVDA']['y']['simpleFreeCashFlow']);self.assertIsNone(rows['DELL']['balance']['combinedLongTermDebt']);self.assertEqual(rows['NVDA']['balance']['currentLongTermDebt'],0)
        self.assertEqual(rows['WMT']['y']['simpleFreeCashFlow'],6815000000)
        self.assertNotIn('reportedChanges',rows['WMT'])

    def test_deterministic(self):
        self.assertEqual(self.good,a.review(*self.raw,dict(reversed(list(self.sources.items()))),self.pins))

    def test_wrong_pin(self):self.check(self.altered(1,lambda d:d.update(asOf='2026-12-09')))
    def test_public_n48(self):self.check(self.altered(0,lambda d:d.update(publication='public_aggregate_noindex'),True))
    def test_wrong_week(self):self.check(self.altered(0,lambda d:d['weekly'].update(end='2026-12-10'),True))
    def test_already_composed(self):self.check(self.altered(0,lambda d:d['daily'].update(financialIntelligence={}),True))
    def test_authority(self):self.check(self.altered(1,lambda d:d.update(publicationAuthorized=True),True))
    def test_duplicate_company(self):self.check(self.altered(1,lambda d:d['companies'].append(d['companies'][0]),True))
    def test_missing_company(self):self.check(self.altered(1,lambda d:d['companies'].pop(),True))
    def test_fact_mutation(self):self.check(self.altered(1,lambda d:d['companies'][0]['facts'][0].update(value=1),True))
    def test_bad_value(self):self.check(self.altered(1,lambda d:d['companies'][0]['q'].update(revenue=True),True))
    def test_missing_fabricated_zero(self):self.check(self.altered(1,lambda d:d['companies'][0]['y'].update(simpleFreeCashFlow=0),True))
    def test_bad_margin(self):self.check(self.altered(1,lambda d:d['companies'][0]['q'].update(operatingMarginPct=10),True))
    def test_bad_period(self):self.check(self.altered(1,lambda d:d['companies'][0]['q'].update(start='2026-01-01'),True))
    def test_source_missing(self):self.check(a.review(*self.raw,{},self.pins))
    def test_source_mutation(self):
        s=self.sources.copy();s['0001045810']+=b' ';self.check(a.review(*self.raw,s,self.pins))
    def test_stale(self):
        # Preserve all exact source bytes, advance requested edition and re-pin edited documents.
        raw=[json.loads(x) for x in self.raw];raw[0]['asOf']=raw[0]['daily']['date']=raw[1]['asOf']=raw[2]['reviewDate']='2026-12-13';raw[2]['currentWeekThroughReview'][1]='2026-12-13';raw=list(map(a.canonical,raw));p=self.pins|dict(asOf='2026-12-13',n48Sha256=a.sha(raw[0]),packetBlob=a.blob(raw[1]),inventoryBlob=a.blob(raw[2]));j=json.loads(raw[1]);j['inventoryBlob']=p['inventoryBlob'];raw[1]=a.canonical(j);p['packetBlob']=a.blob(raw[1]);self.assertEqual(self.check(a.review(*raw,self.sources,p))['reason'],'source_stale_or_future')
    def test_duplicate_json_key(self):
        raw=self.raw.copy();raw[0]=b'{"a":1,"a":2}';self.check(a.review(*raw,self.sources,self.pins|{'n48Sha256':a.sha(raw[0])}))
    def test_nonfinite_json(self):
        raw=self.raw.copy();raw[0]=b'{"a":NaN}';self.check(a.review(*raw,self.sources,self.pins|{'n48Sha256':a.sha(raw[0])}))
    def test_missing_packet(self):self.check(a.review(self.raw[0],None,self.raw[2],self.sources,self.pins))

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.db=str(Path(self.tmp.name)/'r.db');a.initialize(self.db)
    def rec(self,want,result=None):self.check(a.record(self.db,self.good if result is None else result),want)
    def test_replay(self):self.rec('recorded_review');self.rec('duplicate_edition_hold')
    def test_conflicting_payload(self):
        self.rec('recorded_review');r=copy.deepcopy(self.good);r['briefing']['daily']['stockwatch']=None;self.rec('conflicting_receipt_hold',r)
    def test_conflicting_edition(self):
        self.rec('recorded_review');r=a.review(*self.raw,self.sources,self.pins|{'n48Attempt':2});self.rec('conflicting_receipt_hold',r)
    def test_concurrent(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as p:rs=list(p.map(lambda _:a.record(self.db,self.good),range(8)))
        self.assertEqual(sum(r['decision']=='recorded_review' for r in rs),1);self.assertEqual(sum(r['decision']=='duplicate_edition_hold' for r in rs),7)
    def test_crash_before_commit(self):
        code=f'import sqlite3,os;d=sqlite3.connect({self.db!r});d.execute("BEGIN IMMEDIATE");d.execute("INSERT INTO editions VALUES (?,?,?,?)",("bad","x","y",b"z"));os._exit(19)';self.assertEqual(subprocess.run([sys.executable,'-B','-c',code]).returncode,19);self.rec('recorded_review')
        with sqlite3.connect(self.db) as db:self.assertEqual(db.execute('SELECT count(*) FROM editions').fetchone()[0],1)
    def test_lost_response(self):
        p=Path(self.tmp.name)/'payload.json';p.write_bytes(a.canonical(self.good));code=f'import adapter as a,json,os;from pathlib import Path;a._after_commit=lambda:os._exit(19);a.record({self.db!r},json.loads(Path({str(p)!r}).read_bytes()))';self.assertEqual(subprocess.run([sys.executable,'-B','-c',code]).returncode,19);self.rec('duplicate_edition_hold')
    def test_missing_db(self):os.unlink(self.db);self.rec('receipt_unavailable_or_unknown_hold');self.assertFalse(Path(self.db).exists())
    def test_restore_negative_control(self):
        before=Path(self.db).read_bytes();self.rec('recorded_review');Path(self.db).write_bytes(before);self.rec('recorded_review') # not rollback resistant

if __name__=='__main__':unittest.main()
