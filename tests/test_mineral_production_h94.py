import csv,io,sqlite3,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from mineral_production_h94 import OLD,NEW,init_db,ingest,numeric
def encode(fields,rows):
    s=io.StringIO();w=csv.DictWriter(s,fieldnames=fields);w.writeheader();w.writerows(rows);return s.getvalue().encode()
class Test(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:");init_db(self.db)
    def tearDown(self):
        self.db.close()
    def test_numeric(self):
        for v in ("-999","W","NA","--","1,23","1e3","<1",""):
            self.assertIsNone(numeric(v))
        self.assertEqual(numeric("1,234.50"),"1234.50")
        self.assertEqual(numeric("0"),"0")
    def test_older_wide(self):
        r=dict.fromkeys(OLD,"");r.update({"Country":"Chile","Commodity":"Copper","Units":"Metric tons","2015 Production":"0","2016 Production":"W","2015 Footnotes":"Estimated"})
        d=ingest(self.db,"2019",encode(OLD,[r]))
        self.assertEqual(d,{"rows":1,"observations":5,"numericCandidates":1,"unresolved":4})
        self.assertEqual(self.db.execute("SELECT numeric_text,value_note FROM observation WHERE period='2015'").fetchone(),("0","Estimated"))
    def test_newer_no_cross_vintage_or_nonproduction(self):
        r=dict.fromkeys(NEW,"");r.update({"ObjectID":"1","Time Period":"2024","Timeframe":"Annual","Data Type":"Capacity","Value":"123","Unit":"Metric tons"})
        d=ingest(self.db,"2024",encode(NEW,[r]))
        self.assertEqual(d["numericCandidates"],0)
        self.assertEqual(self.db.execute("SELECT raw_value FROM observation").fetchone(),("123",))
    def test_duplicate_identity(self):
        r=dict.fromkeys(NEW,"");r["ObjectID"]="1"
        with self.assertRaises(ValueError):ingest(self.db,"2024",encode(NEW,[r,r]))
if __name__=="__main__":unittest.main()
