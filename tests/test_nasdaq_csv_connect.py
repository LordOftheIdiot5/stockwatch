import unittest,csv,io,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nasdaq_csv_connect as c
from nasdaq_official_csv import HEADER,stamp
T={("FI0009000681","XHEL"):{"listingId":"ref:XHEL:NOKIA","symbol":"NOKIA","isin":"FI0009000681","mic":"XHEL","currency":"EUR"}}
NOW=stamp("2026-12-01T12:45:00Z")
R=["2026-12-01T12:24:00.592000Z","FI0009000681","5.21","","EUR","MONE","10","XHEL","CLOB","2026-12-01T12:24:00.592000Z","XHEL","0001","ALGO"]
def raw(row):
    s=io.StringIO();w=csv.writer(s,delimiter=";");w.writerow(["sep=;"]);w.writerow(HEADER);w.writerow(row);return s.getvalue().encode()
class Tests(unittest.TestCase):
    def test_batch(self):
        s,k=c.make_snapshot([("NordicEquity-posttrade-2026-12-01T1324.csv",raw(R))],NOW,T)
        self.assertEqual(len(s["rows"]),1);self.assertEqual(s["rows"][0]["price"],"5.21")
        self.assertNotIn("publicApproved",s["rows"][0]);self.assertEqual(k["candidateListings"],1)
    def test_wrong_minute(self):
        with self.assertRaises(ValueError):c.check_batch([("NordicEquity-posttrade-2026-12-01T1325.csv",raw(R))],NOW)
    def test_gap(self):
        with self.assertRaises(ValueError):c.check_batch([("NordicEquity-posttrade-2026-12-01T1324.csv",raw(R)),("NordicEquity-posttrade-2026-12-01T1326.csv",raw(R))],NOW)
if __name__=="__main__":unittest.main()
