import sys,unittest,csv,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from research_snapshot_n77 import mining,cells
from mining_source_review_n76 import FIELDS
class Test(unittest.TestCase):
 def test_original_rows(self):
    b=io.StringIO();w=csv.writer(b);w.writerow(FIELDS)
    r=["Copper","World Mine Production and Reserves","Copper","Example","Mine production","","metric tons","2025","W","withheld","Yes","note"]
    w.writerow(r);w.writerow(["Other",*r[1:]])
    d=mining(b.getvalue().encode(),"2026-12-04");self.assertEqual(d["rows"],[r]);self.assertEqual(d["sourceRows"],2)
 def test_sparse(self):
    d={"id":["city","time"],"size":[1,2],"dimension":{"city":{"category":{"index":{"X":0},"label":{"X":"City"}}},"time":{"category":{"index":{"2024":0,"2025":1}}}},"value":{"1":100},"status":{"1":"p"}}
    self.assertEqual(list(cells(d)),[({"city":"X","time":"2025"},{"city":"City","time":"2025"},100,"p")])
if __name__=="__main__":unittest.main()
