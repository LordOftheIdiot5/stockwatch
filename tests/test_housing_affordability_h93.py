import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from housing_affordability_h93 import review
HEADER="REF_AREA,FREQ,MEASURE,UNIT_MEASURE,TIME_PERIOD,OBS_VALUE\n"
ROW="FIN,Q,HPI_YDH,IX,2015-Q1,100\n"
class Test(unittest.TestCase):
 def test_national(self):
    a,b=review((HEADER+ROW).encode())
    self.assertEqual(len(a),1);self.assertFalse(b["published"])
 def test_duplicate(self):
    with self.assertRaises(ValueError):review((HEADER+ROW+ROW).encode())
 def test_wrong_unit(self):
    with self.assertRaises(ValueError):review((HEADER+ROW.replace(",IX,",",EUR,")).encode())
if __name__=="__main__":unittest.main()
