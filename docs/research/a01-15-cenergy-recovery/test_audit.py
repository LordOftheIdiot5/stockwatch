import unittest
from audit import compare, fcf, unique


class Audit(unittest.TestCase):
    def test_exact(self): self.assertEqual(compare(11965000, '11965', 1000, same_context=True), 'exact_display_match')
    def test_scale(self): self.assertEqual(compare(11965000000, '11965', 1000, same_context=True), 'discrepancy_hold')
    def test_wrong_context(self): self.assertEqual(compare(10, '10', 1, same_context=False), 'context_hold')
    def test_rounding(self): self.assertEqual(compare(53073000, '53.1', 1000000, same_context=True), 'rounding_consistent')
    def test_rounding_miss(self): self.assertEqual(compare(44685000, '44.8', 1000000, same_context=True), 'discrepancy_hold')
    def test_negative(self): self.assertEqual(compare(-34086000, '-34086', 1000, same_context=True), 'exact_display_match')
    def test_unit(self):
        with self.assertRaises(ValueError): compare(1, '1', 10, same_context=True)
    def test_nonfinite(self):
        with self.assertRaises(ValueError): compare('NaN', '1', 1, same_context=True)
    def test_fcf(self): self.assertEqual(fcf(-29850, 162285, 402), -192537)
    def test_missing(self):
        with self.assertRaises(ValueError): fcf(1, None, 2)
    def test_wrong_sign(self):
        with self.assertRaises(ValueError): fcf(1, -2, 3)
    def row(self): return dict(metric='revenue', periodStart='2025-01-01', periodEnd='2025-12-31', scope='consolidated_group', currency='EUR', commercialUseAuthorized=False)
    def test_duplicate(self):
        with self.assertRaises(ValueError): unique([self.row(), self.row()])
    def test_authority(self):
        with self.assertRaises(ValueError): unique([dict(self.row(), commercialUseAuthorized=True)])
    def test_unique(self): self.assertEqual(unique([self.row()]), 1)


if __name__ == '__main__': unittest.main()
