import sys,unittest,csv,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from facility_projection_h95 import FIELDS,compact,load,inspect_metadata
class Test(unittest.TestCase):
 def test_roundtrip(self):
    a=[""]*len(FIELDS);a[0]="A1";a[1]="F1";a[5]="Copper";a[13]="-999";a[-1]="-999"
    b=a.copy();b[0]="A2";b[5]="Gold"
    d=compact([a,b]);self.assertEqual(d["uniqueFacilityIds"],1)
    self.assertEqual([[d["strings"][i] for i in r] for r in d["records"]],[a,b])
 def test_duplicate(self):
    a=[""]*len(FIELDS);a[0]="A";a[1]="F"
    s=io.StringIO();w=csv.writer(s);w.writerow(FIELDS);w.writerows([a,a])
    with self.assertRaises(ValueError):load(s.getvalue().encode())
 def test_metadata(self):
    a=inspect_metadata(b"<metadata><attr><attrlabl>Capacity Code</attrlabl><attrdef>Source definition</attrdef></attr></metadata>")
    self.assertIn("Source definition",a[0]["text"])
if __name__=="__main__":unittest.main()
