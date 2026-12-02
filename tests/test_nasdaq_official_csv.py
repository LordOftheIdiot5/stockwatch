import sys,unittest,csv,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nasdaq_official_csv as n
T={("FI0009000681","XHEL"):{"listingId":"ref:XHEL:NOKIA","isin":"FI0009000681","mic":"XHEL","currency":"EUR"}}
NOW=n.stamp("2026-12-01T12:45:00Z")
R=["2026-12-01T12:24:00.592000Z","FI0009000681","5.21","","EUR","MONE","10","XHEL","CLOB","2026-12-01T12:24:00.592000Z","XHEL","0001","ALGO"]
def raw(*rows):
    s=io.StringIO();w=csv.writer(s,delimiter=";");w.writerow(["sep=;"]);w.writerow(n.HEADER);w.writerows(rows);return s.getvalue().encode()
class Tests(unittest.TestCase):
    def test_exact_schema(self):
        a,b=n.select([raw(R)],T,NOW);self.assertEqual(a[0]["price"],"5.21");self.assertEqual(b["candidateListings"],1)
    def test_recent(self):
        self.assertEqual(n.select([raw(R)],T,n.stamp("2026-12-01T12:30:00Z"))[0],[])
    def test_wrong_venue_currency_system(self):
        for i,v in [(4,"SEK"),(8,"OTHR"),(10,"XSTO"),(5,"PERC")]:
            x=R.copy();x[i]=v;self.assertEqual(n.select([raw(x)],T,NOW)[0],[])
    def test_correction_across_files(self):
        x=R.copy();x[12]="CANC";self.assertEqual(n.select([raw(R),raw(x)],T,NOW)[0],[])
    def test_duplicate_conflict(self):
        x=R.copy();x[2]="6.00";self.assertEqual(n.select([raw(R,x)],T,NOW)[0],[])
    def test_reject_schema(self):
        with self.assertRaises(ValueError):list(n.parse(b"bad;header\n1;2"))
if __name__=="__main__":unittest.main()
