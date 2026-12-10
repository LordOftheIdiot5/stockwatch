import copy
import json
import unittest
from pathlib import Path
from datetime import timedelta
from edition_manifest import canonical, digest, day
from weekly_review import completed_window, review_week

ACTUAL = (Path(__file__).parent/'edition-2026-12-10.json').read_bytes()
AS_OF = '2026-12-10'
DATES = completed_window(AS_OF)


class Weekly(unittest.TestCase):
    def setUp(self):
        self.rows = {}
        for i,d in enumerate(DATES):
            x = json.loads(ACTUAL)
            x.update(kind='synthetic', reviewDate=d)
            x['sources']['SEC'].update(indexSha256=digest(d.encode()), sourceClock=d+'T00:00:00Z')
            x['sources']['SEC']['counts']['retainedObservations'] += i*2
            x['sources']['BRREG']['sourceClock'] = DATES[0]
            self.rows[d] = x

    def run_review(self, as_of=AS_OF):
        raw = {d:canonical(x) for d,x in self.rows.items()}
        result = review_week(as_of,raw,{d:digest(x) for d,x in raw.items()})
        self.assertIsNone(result['financialEvents'])
        self.assertIsNone(result['weeklyReturns'])
        self.assertIs(result['productionAuthorized'],False)
        self.assertIs(result['publicationAuthorized'],False)
        return result

    def sec(self): return self.run_review()['weeklyInventoryDelta']['SEC']
    def test_window(self): self.assertEqual(DATES,['2026-11-29','2026-11-30','2026-12-01','2026-12-02','2026-12-03','2026-12-04','2026-12-05','2026-12-06'])
    def test_monday(self): self.assertEqual(completed_window('2026-12-07'),DATES)
    def test_sunday(self): self.assertEqual(completed_window('2026-12-06')[-1],'2026-11-29')
    def test_year_boundary(self): self.assertEqual(completed_window('2027-01-04'),['2026-12-27','2026-12-28','2026-12-29','2026-12-30','2026-12-31','2027-01-01','2027-01-02','2027-01-03'])
    def test_actual_no_history(self):
        r=review_week(AS_OF,{AS_OF:ACTUAL},{AS_OF:digest(ACTUAL)})
        self.assertEqual(r['missingDates'],DATES); self.assertIsNone(r['weeklyInventoryDelta'])
    def test_missing_midweek(self):
        del self.rows[DATES[4]]; r=self.run_review(); self.assertEqual(r['missingDates'],[DATES[4]])
    def test_missing_baseline(self):
        del self.rows[DATES[0]]; self.assertEqual(self.run_review()['missingDates'],[DATES[0]])
    def test_missing_pin(self):
        r=review_week(AS_OF,{d:canonical(x) for d,x in self.rows.items()},{}); self.assertEqual(r['missingDates'],DATES)
    def test_synthetic_week(self):
        r=self.run_review(); self.assertEqual(r['editionKind'],'synthetic'); self.assertEqual(r['weeklyInventoryDelta']['SEC']['counts']['retainedObservations'],14)
    def test_brreg_unknown(self): self.assertEqual(self.run_review()['weeklyInventoryDelta']['BRREG']['reason'],'cohort_unverified_or_changed')
    def test_same_snapshot(self):
        for x in self.rows.values(): x['sources']['SEC']=copy.deepcopy(self.rows[DATES[0]]['sources']['SEC'])
        r=self.sec(); self.assertTrue(r['snapshotUnchanged']); self.assertEqual(r['counts']['retainedObservations'],0)
    def test_net_decrease(self):
        self.rows[DATES[-1]]['sources']['SEC']['counts']['retainedObservations']-=20
        self.assertEqual(self.sec()['counts']['retainedObservations'],-6)
    def test_cohort_midweek_change(self):
        self.rows[DATES[3]]['sources']['SEC']['cohortSha256']='c'*64
        self.assertEqual(self.sec()['reason'],'cohort_unverified_or_changed')
    def test_clock_regression(self):
        self.rows[DATES[3]]['sources']['SEC']['sourceClock']=DATES[1]+'T00:00:00Z'
        self.assertEqual(self.sec()['reason'],'source_clock_regressed')
    def test_equal_clock_changed_index(self):
        self.rows[DATES[3]]['sources']['SEC']['sourceClock']=DATES[2]+'T00:00:00Z'
        self.assertEqual(self.sec()['reason'],'changed_snapshot_without_new_source_clock')
    def test_old_index_reappears(self):
        self.rows[DATES[3]]['sources']['SEC']['indexSha256']=self.rows[DATES[0]]['sources']['SEC']['indexSha256']
        self.assertEqual(self.sec()['reason'],'inconsistent_index_identity')
    def test_same_cohort_changed_count(self):
        self.rows[DATES[2]]['sources']['SEC']['counts']['issuers']+=1
        self.assertEqual(self.sec()['reason'],'cohort_count_inconsistent')
    def test_wrong_date(self):
        self.rows[DATES[3]]['reviewDate']=DATES[4]; self.assertEqual(self.run_review()['reason'],'edition_date_mismatch')
    def test_mixed_kinds(self):
        self.rows[DATES[3]]['kind']='retained_review'; self.assertEqual(self.run_review()['reason'],'mixed_edition_kinds')
    def test_pin_mismatch(self):
        raw={d:canonical(x) for d,x in self.rows.items()}; pins={d:digest(x) for d,x in raw.items()}; pins[DATES[3]]='f'*64
        self.assertEqual(review_week(AS_OF,raw,pins)['reason'],'invalid_week_evidence')
    def test_bad_clock_format(self):
        self.rows[DATES[3]]['sources']['SEC']['sourceClock']='2026-12-2T00:00:00Z'; self.assertEqual(self.run_review()['reason'],'noncanonical_source_clock')
    def test_invalid_asof(self): self.assertEqual(self.run_review('2026-02-30')['reason'],'invalid_week_evidence')
    def test_no_mutation(self):
        before=copy.deepcopy(self.rows); self.run_review(); self.assertEqual(before,self.rows)
