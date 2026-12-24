import csv,io,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_history_gap_cf01 as m
from housing_mortgage_h113 import DIM

class Gaps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.dk,cls.ec=m.load()
    def test_exact_pinned_grids(self):
        r=m.audit(self.dk,self.ec)
        d,e=r["denmark"],r["ecb"]
        self.assertEqual((d["expectedCells"],d["records"],d["internal"],d["leading"],d["trailing"]),(6210,5289,420,417,84))
        self.assertEqual((e["expectedCells"],e["records"],e["internal"],e["leading"],e["trailing"]),(4242,3994,171,77,0))
        self.assertEqual(e["internalByArea"],{"GR":81,"LV":46,"MT":38,"LU":6})
        self.assertEqual(e["unexplainedGridDifference"],23)
        self.assertEqual(sum(d["internalBySegment"].values()),420)
        self.assertFalse(r["publicPublication"])
    def test_grid_invalid(self):
        for rows in ([["2010-01"],["2010-01"]],[["2009-12"]],[]):
            with self.assertRaises(ValueError):m.grid([("a",rows)],m.month,m.month("2010-01"),m.month("2010-03"))
    def test_source_missing_classification(self):
        fields=[*DIM,"KEY","REF_AREA","TIME_PERIOD","OBS_VALUE","OBS_STATUS","UNIT_MULT"]
        buf=io.StringIO();writer=csv.DictWriter(buf,fieldnames=fields);writer.writeheader()
        for area,p,value in [("U2","2010-01","3"),("GR","2010-02","2"),("GR","2010-03","")]:
            writer.writerow({**DIM,"KEY":"MIR.M."+area+".B.A2C.A.R.A.2250.EUR.N","REF_AREA":area,"TIME_PERIOD":p,"OBS_VALUE":value,"OBS_STATUS":"A","UNIT_MULT":"0"})
        # Synthetic prior series: 2010-02 and -03 missing, source rows present/blank.
        ec={"groups":[["GR",[["2010-01",2,"A"]]]]}
        r=m.ecb_recheck(ec,buf.getvalue().encode())
        self.assertEqual((r["reviewedMissingSnapshotCells"],r["numericNowAvailable"],r["sourceRowBlank"],r["sourceRowAbsent"]),(201,1,1,199))
        self.assertEqual(r["recoverableByArea"],{"GR":1})
        self.assertFalse(r["archiveWritten"])
if __name__=="__main__":unittest.main()
