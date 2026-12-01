import copy
import sys
import tomllib
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import check_nasdaq_deploy as m

class DeployTests(unittest.TestCase):
    def setUp(self):
        self.collector=tomllib.loads((m.ROOT/"deploy/nasdaq-cloud/wrangler.toml").read_text())
        self.display=tomllib.loads((m.ROOT/"deploy/nasdaq-current/wrangler.toml").read_text())
    def test_existing_resources(self):
        m.validate(self.collector,self.display)
    def test_no_public_collector(self):
        with self.assertRaises(ValueError):
            m.validate(self.collector|{"workers_dev":True},self.display)
    def test_no_cron_or_rebinding(self):
        for changed in ({"triggers":{"crons":["* * * * *"]}},{"kv_namespaces":[]},{"r2_buckets":[]},{"preview_urls":True}):
            with self.assertRaises(ValueError):m.validate(self.collector|changed,self.display)
    def test_display_contract(self):
        body="Stockwatch Nordic delayed prices Data Delayed 15 minutes Combined dated listing coverage: no raw data or history"
        self.assertEqual(m.verify_body(200,body+" 16 eligible observations"),16)
        self.assertEqual(m.verify_body(503,body+" 0 eligible observations"),0)
        for status,text in [(200,body+" 0 eligible observations"),(503,body+" 1 eligible observations"),(200,"unrelated page"),(403,body+" 1 eligible observations")]:
            with self.assertRaises(ValueError):m.verify_body(status,text)
if __name__=="__main__":unittest.main()
