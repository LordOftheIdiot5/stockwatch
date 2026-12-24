import sys,unittest,io
from pathlib import Path
from openpyxl import load_workbook
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_commodity_metadata_cf01 as m
from test_nordl_commodity_history_cf01 import workbook
class Metadata(unittest.TestCase):
    def test_candidate_metadata_never_approves_rights(self):
        book=load_workbook(io.BytesIO(workbook()))
        s=book.create_sheet("Description")
        s.append(["Copper","LME benchmark from 2005, permission required"])
        s.append(["Gold, benchmark from LBMA since 2015"])
        s.append(["Unrelated text about copper"])
        b=io.BytesIO();book.save(b);book.close()
        r=m.prepare(b.getvalue(),2026*12)
        self.assertEqual(r["numericObservations"],26)
        self.assertEqual(r["definitionMatchedSeries"],2)
        self.assertFalse(r["retentionApproved"]);self.assertFalse(r["archiveWritten"]);self.assertFalse(r["publicPublication"])
        copper=next(x for x in r["seriesReview"] if x["id"]=="copper")
        self.assertEqual(len(copper["matchedRows"]),1)
        self.assertIn("lme",copper["matchedRows"][0]["providerMentions"])
        self.assertIn("permission",copper["matchedRows"][0]["restrictionMentions"])
        self.assertFalse(copper["retentionApproved"])
    def test_missing_sheet_rejected(self):
        with self.assertRaises(ValueError):m.prepare(workbook(),2026*12)
if __name__=="__main__":unittest.main()
