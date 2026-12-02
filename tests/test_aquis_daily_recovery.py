import sys,unittest
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import aquis_daily_recovery as a
NOW=datetime(2026,12,2,12,tzinfo=timezone.utc)
HEADER="Trading date and time;Instrument identification code;Price;Price currency;Quantity;Venue of execution;Publication date and time;Transaction identification code;Flags;Price notation;Trading system\n"
BASE="2026-12-01T15:00:00Z;FI0009000681;4.50;EUR;100;AQEU;2026-12-01T15:00:01Z;abc;ALGO;MONE;CLOB\n"
class Recovery(unittest.TestCase):
    def setUp(self):
        self.inv=[{"id":"ref:XHEL:NOKIA","mic":"XHEL","isin":"FI0009000681","priceDate":None}]
        self.mapping,self.known=a.targets(self.inv,[])
    def parse(self,*rows):
        return a.select((HEADER+"".join(rows)).encode(),self.mapping,self.known,NOW)
    def test_candidate(self):
        rows,s=self.parse(BASE)
        self.assertEqual((rows[0]["mic"],rows[0]["executionMic"],rows[0]["date"]),("XHEL","AQEU","2026-12-01"))
        self.assertFalse(rows[0]["publicApproved"]);self.assertEqual(s["missingBaselineCandidates"],1)
    def test_latest_trade(self):
        newer=BASE.replace("15:00","16:00").replace("4.50","4.60").replace("abc","def")
        self.assertEqual(self.parse(BASE,newer)[0][0]["price"],"4.60")
    def test_correction_withholds(self):
        self.assertEqual(self.parse(BASE,BASE.replace("ALGO","CANC"))[0],[])
    def test_currency_mismatch(self):
        self.assertEqual(self.parse(BASE.replace(";EUR;",";SEK;"))[0],[])
    def test_wrong_date(self):
        with self.assertRaises(ValueError):self.parse(BASE.replace("2026-12-01","2026-12-02"))
    def test_ambiguous_listing(self):
        mapping,_=a.targets(self.inv+[{"id":"other","mic":"XHEL","isin":"FI0009000681"}],[])
        self.assertEqual(mapping,{})
    def test_unknown_schema(self):
        with self.assertRaises(ValueError):a.schema("foo,bar,baz")
    def test_conflicting_trade_id(self):
        self.assertEqual(self.parse(BASE,BASE.replace("4.50","4.51"))[0],[])
if __name__=="__main__":unittest.main()
