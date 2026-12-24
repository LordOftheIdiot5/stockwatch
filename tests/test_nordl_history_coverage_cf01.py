import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_history_coverage_cf01 as m
class History(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.rows=m.discover()
    def row(self,dataset,source,freq):
        return next(r for r in self.rows if (r["dataset"],r["sourceCode"],r["frequency"])==(dataset,source,freq))
    def test_real_housing_periods(self):
        for dataset,source,freq,first,last,n in [
            ("housing-uk-h93-compact","UK","monthly","2016-09","2026-09",16900),
            ("housing-history-h109","DK","quarterly","2015Q1","2026Q2",5289),
            ("housing-finland-h110","FII","quarterly","2015Q1","2026Q3",2820),
            ("housing-n77","EU","annual","2006","2025",299),
            ("housing-netherlands-n85","NL","annual","2015","2025",165)]:
            row=self.row(dataset,source,freq)
            self.assertEqual((row["firstPeriod"],row["lastPeriod"],row["records"]),(first,last,n))
    def test_mortgage_and_missing_periods(self):
        row=self.row("housing-mortgage-h113","ECB","monthly")
        self.assertEqual((row["firstPeriod"],row["lastPeriod"],row["records"]),("2010-01","2026-10",3994))
        self.assertTrue(all(r["internalMissingSeriesPeriods"]>=0 and r["distinctSeriesPeriods"]<=r["records"] for r in self.rows))
    def test_source_types_and_scope(self):
        self.assertEqual({r["kind"] for r in self.rows},{"housing","mortgage_rates","materials_statistics"})
        self.assertTrue(all(r["evidenceType"]=="validated_repository_snapshot" and not r["liveArchiveReadbackVerified"] and not r["publicPublication"] for r in self.rows))
        self.assertTrue(all("snapshotSha256" in r and len(r["snapshotSha256"])==64 for r in self.rows))
    def test_period_validation(self):
        self.assertEqual(m.period("2026M10"),m.period("2026-10"))
        for bad in ("2026Q5","2026-13","2026M00","unknown",None):
            with self.assertRaises(ValueError):m.period(bad)
if __name__=="__main__":unittest.main()
