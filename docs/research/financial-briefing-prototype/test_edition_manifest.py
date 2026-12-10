import copy
import json
import unittest
from pathlib import Path
from edition_manifest import canonical, digest, create_review_edition, compare_daily, load_pinned, DAY

ROOT = Path(__file__).resolve().parents[3]
SEC = (ROOT/'data/sec-companyfacts/index.json').read_bytes()
BRREG = (ROOT/'docs/research/snapshots/brreg-2026-12-09-index.json').read_bytes()
ACTUAL = create_review_edition(SEC, BRREG)


class Editions(unittest.TestCase):
    def setUp(self):
        self.a = json.loads(ACTUAL)
        self.a.update(kind='synthetic', reviewDate='2026-12-09')
        self.a['sources']['SEC'].update(sourceClock='2026-12-09T00:00:00Z', indexSha256='a'*64)
        self.b = copy.deepcopy(self.a)
        self.b['reviewDate'] = DAY
        self.b['sources']['SEC'].update(sourceClock='2026-12-10T00:00:00Z', indexSha256='b'*64)
        self.b['sources']['SEC']['counts']['retainedObservations'] += 10

    def compare(self):
        a,b = canonical(self.a),canonical(self.b)
        r = compare_daily(a,b,digest(a),digest(b))
        self.assertIs(r['publicationAuthorized'],False)
        self.assertIs(r['productionAuthorized'],False)
        self.assertIsNone(r['weeklyChange'])
        return r

    def test_real_manifest(self):
        x=load_pinned(ACTUAL,digest(ACTUAL)); self.assertEqual(x['sources']['SEC']['counts']['retainedObservations'],33341)
        self.assertEqual(x['sources']['BRREG']['counts']['observations'],1041)
        self.assertIsNone(x['sources']['BRREG']['cohortSha256'])
    def test_exact_repeat(self): self.assertEqual(ACTUAL,create_review_edition(SEC,BRREG))
    def test_actual_no_prior(self): self.assertEqual(compare_daily(None,ACTUAL,None,digest(ACTUAL))['reason'],'prior_accepted_edition_unavailable')
    def test_mutated_input(self):
        with self.assertRaises(ValueError): create_review_edition(SEC+b' ',BRREG)
    def test_synthetic_delta(self): self.assertEqual(self.compare()['dailyInventoryDelta']['SEC']['counts']['retainedObservations'],10)
    def test_no_brreg_cohort(self): self.assertEqual(self.compare()['dailyInventoryDelta']['BRREG']['status'],'cohort_unverified_or_changed')
    def test_changed_cohort(self):
        self.b['sources']['SEC']['cohortSha256']='c'*64; self.assertEqual(self.compare()['dailyInventoryDelta']['SEC']['status'],'cohort_unverified_or_changed')
    def test_same_index_changed_count(self):
        self.b['sources']['SEC']['indexSha256']='a'*64; self.assertEqual(self.compare()['dailyInventoryDelta']['SEC']['status'],'inconsistent_index_identity')
    def test_same_index_same_data(self):
        self.b['sources']['SEC']=copy.deepcopy(self.a['sources']['SEC']); self.assertEqual(self.compare()['dailyInventoryDelta']['SEC']['counts']['retainedObservations'],0)
    def test_negative_net_change(self):
        self.b['sources']['SEC']['counts']['retainedObservations']-=20; self.assertEqual(self.compare()['dailyInventoryDelta']['SEC']['counts']['retainedObservations'],-10)
    def test_regressed_clock(self):
        self.b['sources']['SEC']['sourceClock']='2026-12-08T00:00:00Z'; self.assertEqual(self.compare()['dailyInventoryDelta']['SEC']['status'],'source_clock_regressed')
    def test_future_clock(self):
        self.b['sources']['SEC']['sourceClock']='2026-12-11T00:00:00Z'; self.assertEqual(self.compare()['reason'],'invalid_edition_evidence')
    def test_wrong_method(self): self.b['method']='different'; self.assertEqual(self.compare()['reason'],'invalid_edition_evidence')
    def test_wrong_kind(self): self.b['kind']='retained_review'; self.assertEqual(self.compare()['reason'],'incompatible_or_nonadjacent_editions')
    def test_gap(self): self.b['reviewDate']='2026-12-11'; self.assertEqual(self.compare()['reason'],'incompatible_or_nonadjacent_editions')
    def test_same_day(self):
        self.a['reviewDate']=DAY; self.assertEqual(self.compare()['reason'],'incompatible_or_nonadjacent_editions')
    def test_forged_pin(self):
        a,b=canonical(self.a),canonical(self.b); self.assertEqual(compare_daily(a,b,'d'*64,digest(b))['reason'],'invalid_edition_evidence')
    def test_noncanonical_bytes(self):
        a,b=canonical(self.a),canonical(self.b)+b' '; self.assertEqual(compare_daily(a,b,digest(a),digest(b))['reason'],'invalid_edition_evidence')
    def test_unknown_fields(self): self.b['rank']=1; self.assertEqual(self.compare()['reason'],'invalid_edition_evidence')
    def test_authority_forgery(self): self.b['productionAuthorized']=True; self.assertEqual(self.compare()['reason'],'invalid_edition_evidence')
    def test_bool_count(self): self.b['sources']['SEC']['counts']['issuers']=True; self.assertEqual(self.compare()['reason'],'invalid_edition_evidence')
    def test_missing_count(self): del self.b['sources']['SEC']['counts']['issuers']; self.assertEqual(self.compare()['reason'],'invalid_edition_evidence')
