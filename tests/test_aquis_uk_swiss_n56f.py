import sys,unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from aquis_uk_swiss_review_n56f import discover,permitted_units
class UKReview(unittest.TestCase):
 def test_source_links(self):
  base="https://aquis-public-files.s3.eu-west-2.amazonaws.com/market_data/production/UK_POST_"
  html=f'<a href="{base}2026-12-01.csv">Old</a><a href="{base}2026-12-02.csv">Previous</a><a href="{base}2026-12-03.csv">Current</a>'
  self.assertEqual(discover(html,date(2026,12,3)),base+"2026-12-02.csv")
  with self.assertRaises(ValueError):discover(html.replace("aquis-public-files.s3.eu-west-2.amazonaws.com","example.org"),date(2026,12,3))
 def test_currency_scope(self):
  self.assertIn("GBX",permitted_units("XLON"));self.assertNotIn("GBX",permitted_units("XSWX"));self.assertEqual(permitted_units("XSWX"),{"CHF"})
if __name__=="__main__":unittest.main()
