"""Offline regression for the two bars used by the scanner."""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from scan import score, BASELINE_DAYS
from last_known import company_row


class PricePair(unittest.TestCase):
    def setUp(self):
        self.bars = [dict(date=str(date(2026, 8, 1) + timedelta(days=i)), close=1, volume=1)
                     for i in range(BASELINE_DAYS+2)]
        self.bars[-2].update(date="2026-12-11", close=0.003125)
        self.bars[-1].update(date="2026-12-14", close=0.00325)

    def test_weekend_and_failure(self):
        row = score(self.bars)
        self.assertEqual(row["close"], 0.00325)
        self.assertEqual(row["changePct"], 4)
        self.assertAlmostEqual((row["close"]/row["previous"]["close"]-1)*100,row["changePct"])
        self.assertEqual(row["previous"], dict(date="2026-12-11", close=0.003125))
        entry = dict(ticker="A", name="A", currency="EUR")
        old = dict(**entry, **row, sessionComplete=False, priceObservedAt="2026-12-14T11:00:00Z")
        kept = company_row(entry, None, old, "2026-12-15", "now", None)
        self.assertEqual(kept["priceStatus"], "retained")
        for key in ("previous","close","sessionComplete","priceObservedAt"):
            self.assertEqual(kept[key], old[key])
        self.assertNotIn("previous", company_row(dict(entry,currency="USD"), None, old, "2026-12-15","now",None))

    def test_bad_prior(self):
        for k,v in (("date","2026-12-14"),("date","2026-02-31"),("close",0),("close",float("nan")),("close",True)):
            self.assertIsNone(score(self.bars[:-2]+[dict(self.bars[-2],**{k:v}),self.bars[-1]]))

    def test_dated_migration_requires_exact_old_observation(self):
        from last_known import recover_previous
        seed = dict(ticker="A", name="Example", mic="XSTO", currency="SEK", date="2026-12-15",
                    close=51, previous={"date":"2026-12-14","close":50})
        old = dict(seed, priceStatus="retained", spark=[50,51], changePct=2)
        del old["previous"]
        for change in (dict(mic="XHEL"), dict(date="2026-12-16"), dict(currency="EUR"),
                       dict(spark=[49,51]), dict(priceStatus="reported"), dict(changePct=5)):
            row = dict(old, **change)
            recover_previous(row,seed)
            self.assertNotIn("previous",row)
        recover_previous(old,seed)
        self.assertEqual(old["previous"],seed["previous"])
