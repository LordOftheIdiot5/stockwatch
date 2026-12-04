import json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from exchange_identity import valid_isin
from aquis_daily_recovery import targets
from cboe_daily_recovery import mapping
EXPECTED=[["ref:XHEL:STE A","STEAV","FI0009005953","XHEL","EUR"],["registry:XHEL:BBG000BVTW60","METSA","FI0009000640","XHEL","EUR"],["registry:XHEL:BBG006X0TY67","SSABAH","SE0000171100","XHEL","EUR"],["registry:XHEL:BBG003569DH8","SOSI1","SE0001057910","XHEL","EUR"],["registry:XSTO:BBG00K665G31","CIBUS","SE0010832204","XSTO","SEK"],["registry:XCSE:BBG000C7VJK2","AAB","DK0060868966","XCSE","DKK"]]
EXPECTED.append(["registry:XCSE:BBG000BQYT35","UIE","MT0002400118","XCSE","DKK"])
class NordicIdentity(unittest.TestCase):
    def test_exact_targets(self):
        inv=json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"]
        fixed=json.loads((ROOT/"scripts/nasdaq_official_csv_targets.json").read_text())["records"]
        by_id={r["id"]:r for r in inv}
        by_fixed={r["listingId"]:r for r in fixed}
        self.assertEqual(len(by_id),len(inv))
        self.assertEqual(len(by_fixed),len(fixed))
        a,_=targets(inv,fixed)
        c,_=mapping(inv,fixed)
        for id,symbol,isin,mic,ccy in EXPECTED:
            self.assertTrue(valid_isin(isin))
            self.assertEqual(by_id[id]["mic"],mic)
            self.assertEqual(by_fixed[id],dict(listingId=id,symbol=symbol,isin=isin,mic=mic,currency=ccy))
            self.assertEqual(a[(isin,ccy)]["listingId"],id)
            self.assertEqual(c[(isin,ccy)],id)
if __name__=="__main__":unittest.main()
