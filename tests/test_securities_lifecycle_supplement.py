import copy,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from securities_lifecycle_supplement import review_supplement

class Supplement(unittest.TestCase):
    def setUp(self):
        base=ROOT/'docs/research/snapshots'
        self.p=json.loads((base/'securities-lifecycle-supplement-r2-2026-12-10.json').read_text())
        self.old=[]
        for name in ('securities-lifecycle-pilot-2026-12-10.json','securities-splits-review-2026-12-10.json','securities-other-actions-2026-12-10.json'):
            self.old.extend(json.loads((base/name).read_text())['events'])
    def run_review(self,k='2026-12-10'):return review_supplement(self.p,self.old,knowledge_day=k)
    def test_review_only(self):
        r=self.run_review();self.assertEqual(len(r['events']),10)
        self.assertFalse(any(r[k] for k in ('collectionAuthorized','priceAdjustmentAuthorized','productionAuthorized')))
    def test_knowledge_cutoff(self):
        r=self.run_review('2026-12-09');self.assertEqual(r['events'],[]);self.assertEqual(r['sources'],{})
    def test_pending_and_conditional_not_effective(self):
        for r in self.run_review('2027-01-01')['events']:
            for m in r['milestones']:
                if m['status']=='unverified':self.assertIsNone(m['date'])
        r=next(r for r in self.run_review()['events'] if r['eventId'].startswith('martela'))
        self.assertIsNone(r['facts']['actualAdmittedShares']);self.assertTrue(any(m['status']=='conditional_expected' for m in r['milestones']))
    def test_akva_no_disputed_time(self):
        r=next(r for r in self.run_review()['events'] if r['eventId'].startswith('akva'))
        self.assertIsNone(r['facts']['receiptTimestamp'])
        self.assertEqual(next(m for m in r['milestones'] if m['kind']=='application_receipt_announcement')['precision'],'date')
    def test_martela_counts(self):
        f=next(r['facts'] for r in self.run_review()['events'] if r['eventId'].startswith('martela'))
        self.assertEqual(f['preexistingSharesIncludingK']+f['compensationNewShares']+f['paidIssueNewShares'],20698114)
        self.assertEqual(f['convertedKShares']+f['compensationNewShares']+f['paidIssueNewShares'],16663702)
    def test_mutated_revision_rejected(self):
        for key,value in [('schemaVersion',True),('reviewedDate','2026-12-09'),('authorization',{'production':True})]:
            p=copy.deepcopy(self.p);p[key]=value
            with self.assertRaisesRegex(ValueError,'unreviewed'):review_supplement(p,self.old,knowledge_day='2026-12-10')
        self.p['events'][0]['facts']['receiptTimestamp']='2026-12-08T08:28:06+01:00'
        with self.assertRaisesRegex(ValueError,'unreviewed'):self.run_review()
    def test_original_identity_rejected(self):
        self.old[0]['mic']='WRONG'
        with self.assertRaisesRegex(ValueError,'identity'):self.run_review()
    def test_original_duplicate_rejected(self):
        self.old[-1]=self.old[0]
        with self.assertRaisesRegex(ValueError,'scope'):self.run_review()
    def test_no_mutation(self):
        before=copy.deepcopy((self.p,self.old));result=self.run_review();result['events'][0]['facts'].clear()
        self.assertEqual((self.p,self.old),before)

if __name__=='__main__':unittest.main()
