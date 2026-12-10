import unittest
from screen import screen,load

def row(**m):
    return dict(metrics=m,listingIds=['x'],issuerLei='test',currency='EUR',periodStart='2025-01-01',periodEnd='2025-12-31')

class TestScreen(unittest.TestCase):
    def test_missing(self): self.assertIsNone(screen(row())['reportedRevenueMargin'])
    def test_zero(self): self.assertIsNone(screen(row(revenue='0',operatingIncome='3'))['reportedRevenueMargin'])
    def test_concepts(self):
        r=screen(row(revenue='100',revenueFromContracts='80',operatingIncome='20'))
        self.assertEqual(r['reportedRevenueMargin'],'0.2'); self.assertEqual(r['contractRevenueMargin'],'0.25'); self.assertIn('distinct_revenue_concepts',r['flags'])
    def test_negative_cash(self): self.assertIn('profit_negative_ocf',screen(row(operatingIncome='10',operatingCashFlow='-1'))['flags'])
    def test_loss_cash(self): self.assertIn('loss_positive_ocf',screen(row(operatingIncome='-10',operatingCashFlow='1'))['flags'])
    def test_balance(self): self.assertEqual(screen(row(assets='100',equity='40',liabilities='60'))['balanceGap'],'0')
    def test_bad_number(self):
        with self.assertRaises(ValueError): screen(row(revenue='NaN'))
    def test_bad_pin(self):
        with self.assertRaises(ValueError): load(b'{}')
    def test_no_authority(self): self.assertFalse(screen(row())['productionAuthorized'])
    def test_period(self):
        r=row();r['periodStart']='2026-01-01'
        with self.assertRaises(ValueError): screen(r)
    def test_no_contract_alias(self): self.assertIsNone(screen(row(revenueFromContracts='100',operatingIncome='5'))['reportedRevenueMargin'])
    def test_no_loss_ratio(self): self.assertIsNone(screen(row(operatingIncome='-10',operatingCashFlow='1'))['ocfToOperatingIncome'])
