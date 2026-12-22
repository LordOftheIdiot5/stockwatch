"""Offline contract check for narrow scan push paths; no external calls."""
import fnmatch,re,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
EXCLUDED={"scripts/nordl_eia_monthly_cf02.py","scripts/nordl_usgs_history_cf02.py","scripts/nordl_usgs_normalize_cf02.py","scripts/nordl_usgs_vintage_cf02.py"}
class ScanScope(unittest.TestCase):
    def setUp(self):
        self.text=(ROOT/".github/workflows/scan.yml").read_text()
        block=self.text.split("  push:",1)[1].split("  schedule:",1)[0]
        self.paths=re.findall(r"^      - '([^']+)'$",block,re.M)
    def matches(self,paths):
        def match(path):
            include=False
            for pattern in self.paths:
                neg=pattern.startswith("!")
                if fnmatch.fnmatchcase(path,pattern.lstrip("!")):include=not neg
            return include
        return any(match(path) for path in paths)
    def test_exact_ordered_exclusions(self):
        self.assertEqual(self.paths,["watchlist.json","scripts/**",*["!"+p for p in sorted(EXCLUDED)],".github/workflows/scan.yml"])
    def test_review_only_does_not_trigger(self):
        for p in EXCLUDED:self.assertFalse(self.matches([p,"docs/review.md"]))
    def test_mixed_runtime_still_triggers(self):
        for p in ("scripts/scan.py","scripts/economic_feeds.py","watchlist.json",".github/workflows/scan.yml"):
            self.assertTrue(self.matches([*EXCLUDED,p]))
    def test_existing_schedule_and_release_gate(self):
        self.assertEqual(re.findall(r'^    - cron: "([^"]+)"$',self.text,re.M),["5 6-17 * * 1-5","20 22 * * 1-5","5 9,15 * * 0,6"])
        self.assertIn("  workflow_dispatch:",self.text)
        final=(ROOT/".github/workflows/final-release-check.yml").read_text()
        self.assertIn("'scripts/**'",final)
        self.assertIn("'tests/**'",final)
    def test_official_enrichment_is_step_local_and_opt_in(self):
        switch = "STOCKWATCH_OFFICIAL_ENRICHMENT"
        self.assertEqual(self.text.count(switch), 2)
        steps = self.text.split("\n      - ")
        enabled = [s for s in steps if switch in s]
        self.assertEqual(len(enabled), 1)
        self.assertIn("        env:\n          STOCKWATCH_OFFICIAL_ENRICHMENT: ${{ vars.STOCKWATCH_OFFICIAL_ENRICHMENT }}\n"
                      "        run: python scripts/news_universe.py", enabled[0])
        self.assertIn("        continue-on-error: true", enabled[0])
        collector = (ROOT / "scripts/news_universe.py").read_text(encoding="utf-8")
        self.assertIn('if os.getenv("STOCKWATCH_OFFICIAL_ENRICHMENT") == "1" else None', collector)

if __name__=="__main__":unittest.main()
