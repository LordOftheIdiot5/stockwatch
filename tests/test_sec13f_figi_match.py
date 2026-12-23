import sys,tempfile,unittest,zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from sec13f_figi_match import match
from sec13f_source import REQUIRED
F="BBG000BBJQV0"
BRIDGE={"records":[{"listingId":"XNAS:NVDA","status":"candidate","candidates":[{"figi":F,"compositeFIGI":F,"shareClassFIGI":"BBG001S5S399"}]}]}
def fixture(p,duplicate=False):
    h=["A","1","123456789",F,"100","2","SH","",""]
    option=["A","2","123456789",F,"200","3","SH","PUT","1"]
    with zipfile.ZipFile(p,"w") as z:
        for tab,rs in {"SUBMISSION":[["A","14-AUG-2026","13F-HR/A","1","30-JUN-2026"]],"COVERPAGE":[["A","RESTATEMENT","Manager","13F HOLDINGS REPORT"]],"INFOTABLE":[h,option,h if duplicate else ["A","3","123456789","","100","2","SH","",""]]}.items():
            z.writestr(tab+".tsv",chr(9).join(REQUIRED[tab].split())+chr(10)+chr(10).join(chr(9).join(r) for r in rs)+chr(10))
class MatchTests(unittest.TestCase):
    def test_match_separates_options_and_amendments(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"x.zip";fixture(p);x=match(p,BRIDGE)
            self.assertEqual(x["counts"]["matchedRows"],2)
            self.assertEqual(x["counts"]["shareRowsWithoutOption"],1)
            self.assertEqual(x["counts"]["optionRows"],1)
            self.assertEqual(x["counts"]["level:figi"],2)
            self.assertEqual(x["counts"]["level:compositeFIGI"],2)
            self.assertEqual(x["verifiedHoldings"],0)
    def test_private_manager_review(self):
        from sec13f_figi_match import manager_review
        row=dict(form="13F-HR", sourceRowKey="1", accession="acc", managerCIK="00091",
                 listingId="A", filingDate="2025-04-15", reportPeriod="2025-03-31",
                 sourceFIGI=F, quantityType="SH", putCall="", otherManagerReferencePresent=False,
                 reportedQuantity="11", amendmentType="", classification="shareRowsWithoutOption")
        result=manager_review([row],"2025-05-01")
        self.assertEqual(result[0]["kind"],"manager_position")
        self.assertNotIn("fundId",result[0])
        self.assertNotIn("reportedQuantity",result[0])
        for bad in (dict(putCall="CALL"),dict(quantityType="PRN"),dict(otherManagerReferencePresent=True),
                    dict(form="13F-HR/A"),dict(amendmentType="NEW HOLDINGS"),dict(filingDate="2026-01-01"),
                    dict(filingDate="2025-01-01"),dict(reportedQuantity="0")):
            self.assertEqual(manager_review([dict(row, **bad)],"2025-05-01"),[])
        for other in (dict(sourceRowKey="2"),dict(accession="other",form="13F-HR/A",listingId="B"),
                      dict(managerCIK="91", accession="other")):
            self.assertEqual(manager_review([row,dict(row, **other)],"2025-05-01"),[])
    def test_duplicate_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"x.zip";fixture(p,True)
            with self.assertRaisesRegex(ValueError,"duplicate"):match(p,BRIDGE)
