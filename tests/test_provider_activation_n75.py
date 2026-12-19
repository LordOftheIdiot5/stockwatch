import os,unittest,sys
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from provider_activation_n75 import figi,alpaca
class Providers(unittest.TestCase):
    def test_domain_and_mapping(self):
        def fake(url,headers,body):
            self.assertEqual(url,"https://api.openfigi.com/v3/mapping")
            self.assertEqual(body[0]["idValue"],"BBG000B9XRY4")
            self.assertEqual(body[1]["idValue"],"US0378331005")
            return [{"data":[{"ticker":"AAPL","figi":"BBG000B9XRY4"}]},{"warning":"No identifier found."}]
        self.assertEqual(figi(fake)["status"],"verified")
    def test_missing_keys(self):
        with patch.dict(os.environ,{},clear=True):self.assertEqual(alpaca(lambda *a: self.fail())["status"],"credentials-required")
    def test_read_only(self):
        with patch.dict(os.environ,{"ALPACA_API_KEY":"fixture","ALPACA_API_SECRET":"fixture"}):
            def fake(url,headers):
                self.assertIn("data.alpaca.markets/v2/stocks/trades/latest",url)
                self.assertIn("feed=iex",url)
                return {"trades":{"AAPL":{"p":123.45,"t":datetime.now(timezone.utc).isoformat()},"MSFT":{"p":234.56,"t":datetime.now(timezone.utc).isoformat()}}}
            result=alpaca(fake)
            self.assertEqual(result["validObservations"],2)
            self.assertNotIn("123.45",str(result))
            self.assertFalse(result["publicationApproved"])
if __name__=="__main__":unittest.main()
