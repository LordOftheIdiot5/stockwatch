import unittest
from guard import compare, revision, fcf, unique


class Guard(unittest.TestCase):
    def test_novotek_exact(self): self.assertEqual(compare(44685000, '44685', 1000), 'exact_display_match')
    def test_novotek_prior(self): self.assertEqual(compare(44685000, '44.8', 1000000), 'difference_hold')
    def test_newcap(self): self.assertEqual(compare(11965000000, '11965', 1000), 'difference_hold')
    def test_scope(self): self.assertEqual(compare(100, '100', 1, False), 'context_hold')
    def test_rounding(self): self.assertEqual(compare(6120800000, '6121', 1000000), 'rounding_consistent')
    def test_unit(self):
        with self.assertRaises(ValueError): compare(1, '1', 10)
    def test_nonfinite(self):
        with self.assertRaises(ValueError): compare('NaN', '1', 1)
    def test_fcf(self): self.assertEqual(fcf(44685, 1957, 927), 41801)
    def test_missing(self):
        with self.assertRaises(ValueError): fcf(1, None, 1)
    def test_sign(self):
        with self.assertRaises(ValueError): fcf(1, -1, 1)
    def row(self): return dict(issuer='N', metric='OCF', period='2025', currency='SEK', scope='group', published='2026-02-13', value=44800, publicationAuthorized=False)
    def test_revision(self):
        a=self.row(); b=dict(a, published='2026-04-09', value=44685); r=revision(a,b); self.assertEqual(r['old']['value'],44800); self.assertFalse(r['correctionAuthorized'])
    def test_revision_scope(self):
        with self.assertRaises(ValueError): revision(self.row(),dict(self.row(),scope='parent',published='2026-04-09'))
    def test_revision_chronology(self):
        with self.assertRaises(ValueError): revision(self.row(),self.row())
    def test_duplicate(self):
        with self.assertRaises(ValueError): unique([self.row(), self.row()])
    def test_permission(self):
        with self.assertRaises(ValueError): unique([dict(self.row(),publicationAuthorized=True)])
    def test_unique(self): self.assertEqual(unique([self.row()]),1)
