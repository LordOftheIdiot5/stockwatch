import json
from pathlib import Path
import unittest
from filing_review import scan, git_blob, INDEX

ROOT=Path(__file__).resolve().parents[3]
IDX=(ROOT/'data/sec-companyfacts/index.json').read_bytes()
RAW=(ROOT/'data/sec-companyfacts/0002115436.json').read_bytes()
PIN='5fe68c1faddc1bb1ad9431ba4b3eef78aac30723'
CIK='0002115436'


class Filing(unittest.TestCase):
    def run_scan(self, raw=RAW, pin=PIN, start='2026-11-01', end='2026-11-30', index=IDX, cik=CIK):
        r=scan(index,raw,cik,pin,start,end)
        self.assertIs(r['productionAuthorized'],False)
        self.assertIs(r['publicationAuthorized'],False)
        self.assertIsNone(r['newlyAcquired'])
        self.assertIsNone(r['financialEvents'])
        return r

    def mutate(self, fn):
        d=json.loads(RAW); fn(d); raw=json.dumps(d).encode()
        return self.run_scan(raw=raw,pin=git_blob(raw))

    def test_actual_pins(self): self.assertEqual((git_blob(IDX),git_blob(RAW)),(INDEX,PIN))
    def test_actual_inventory(self):
        r=self.run_scan(); self.assertEqual((r['status'],r['records'],r['accessions']),('review_only',60,2))
        self.assertEqual([(g['filed'],g['facts']) for g in r['matching']],[('2026-11-02',30)])
    def test_actual_completed_week(self): self.assertEqual(self.run_scan(start='2026-11-30',end='2026-12-06')['matching'],[])
    def test_actual_current_week(self): self.assertEqual(self.run_scan(start='2026-12-07',end='2026-12-10')['matching'],[])
    def test_mutated_snapshot(self): self.assertEqual(self.run_scan(raw=RAW+b' ')['reason'],'input_identity_mismatch')
    def test_mutated_index(self): self.assertEqual(self.run_scan(index=IDX+b' ')['reason'],'input_identity_mismatch')
    def test_future_window(self): self.assertEqual(self.run_scan(end='2026-12-11')['status'],'hold')
    def test_inverted_window(self): self.assertEqual(self.run_scan(start='2026-12-01')['status'],'hold')
    def test_wrong_cik(self): self.assertEqual(self.run_scan(cik='0001045810')['status'],'hold')
    def test_count_mismatch(self): self.assertEqual(self.mutate(lambda d:d['records'].pop(next(iter(d['records']))))['status'],'hold')
    def test_wrong_source(self): self.assertEqual(self.mutate(lambda d:next(iter(d['records'].values())).update(sourceUrl='https://example.com'))['status'],'hold')
    def test_conflicting_filing(self): self.assertEqual(self.mutate(lambda d:next(iter(d['records'].values())).update(filed='2026-08-04'))['reason'],'accession_metadata_conflict')
    def test_wrong_fact_key(self): self.assertEqual(self.mutate(lambda d:next(iter(d['records'].values())).update(tag='Other'))['status'],'hold')
    def test_invalid_date(self): self.assertEqual(self.run_scan(start='2026-02-30')['status'],'hold')
