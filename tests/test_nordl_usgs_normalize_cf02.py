import io,sys,unittest
from pathlib import Path
from unittest.mock import patch
from openpyxl import Workbook
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_usgs_normalize_cf02 as m
def fixture():
    name="Lithium statistics";first,fields=m.TABLES["lithium"][name]
    end=m.src.SOURCES["lithium"][0]
    rows=[["LITHIUM STATISTICS1"],["U.S. GEOLOGICAL SURVEY"],[m.UNIT_LINES["lithium"]],
          ["Last modification: fixture"],["Year",*[x[1] for x in fields]]]
    for y in range(first,end+1):rows.append([y,1,2,"W",None,5,6,7,8,9])
    rows.append(["1 Original notes"])
    return rows
class Normalize(unittest.TestCase):
    def test_scopes_and_markers(self):
        r=m.normalized_sheet("lithium","Lithium statistics",fixture())
        self.assertEqual(len(r["series"]),9)
        self.assertEqual(r["series"][2]["observations"][0],{"year":1900,"status":"source_text_review","value":None,"sourceText":"W"})
        self.assertEqual(r["series"][3]["observations"][0]["status"],"blank_or_uncached")
        self.assertEqual(r["series"][6]["unitCandidate"],"metric tons gross weight")
        self.assertEqual(r["series"][8]["unitCandidate"],"metric tons lithium carbonate equivalent")
        self.assertEqual(r["series"][5]["measureKind"],"annual_unit_value_1998_dollars")
        self.assertEqual(r["sourceNotes"][0]["sourceText"],"1 Original notes")
    def test_fail_closed(self):
        for i,j,val in [(2,0,"unknown units"),(4,1,"different metric"),(5,0,1901)]:
            rows=fixture();rows[i][j]=val
            with self.assertRaises(ValueError):m.normalized_sheet("lithium","Lithium statistics",rows)
        with self.assertRaises(ValueError):m.normalize(b"changed","lithium")
    def test_unknown_text_not_number_and_zero(self):
        self.assertEqual(m.cell("10 e")["sourceText"],"10 e")
        self.assertIsNone(m.cell("10 e")["value"])
        self.assertEqual(m.cell(0)["value"],0)
        with self.assertRaises(ValueError):m.cell(True)
    def test_exact_duplicate_year_preserves_conflicts(self):
        rows=fixture()
        duplicate=list(rows[-2]);duplicate[1]=99
        rows.insert(-1,duplicate)
        label=("lithium","Lithium statistics",128,2021)
        with patch.dict(m.REVIEWED_DUPLICATES,{label:m.row_digest(duplicate)}):
            r=m.normalized_sheet("lithium","Lithium statistics",rows)
        point=r["series"][0]["observations"][-1]
        self.assertEqual(point["status"],"duplicate_year_conflict")
        self.assertIsNone(point["value"])
        self.assertEqual([x["value"] for x in point["sourceAlternatives"]],[1,99])
        self.assertEqual(r["series"][1]["observations"][-1]["duplicateSourceRows"],[127,128])
        self.assertEqual(r["withheldPrimaryNumericCells"],1)
        self.assertEqual(r["additionalDuplicateNumericCells"],7)
        self.assertEqual(r["duplicateYearRows"][0]["row"],128)
        with self.assertRaises(ValueError):m.normalized_sheet("lithium","Lithium statistics",rows)
    def test_source_notes_only(self):
        r=m.normalized_sheet("lithium","Lithium statistics",fixture())
        self.assertEqual(m.note_review([r]),[{"sheet":"Lithium statistics","row":128,"column":1,"text":"1 Original notes"}])
    def test_recent_comparison_never_splices(self):
        doc={"schemaVersion":1,"source":"USGS Mineral Commodity Summaries 2026","sourceUrl":m.RECENT_SOURCE,
             "license":"CC0-1.0","fields":m.RECENT_FIELDS,"sha256":"a"*64,"rows":[]}
        for y in ("2024","2025"):
            doc["rows"].append(["LITHIUM","World Mine Production and Reserves","Lithium","World total","Production","Mine production: rounded","metric tons",y,"1","Estimated. -- Excludes U.S. production.","Yes","notes"])
        hist=[{"id":m.HISTORICAL_WORLD["lithium"],"lastNumericYear":2021}]
        result=m.compare_recent("lithium",hist,doc)
        self.assertEqual(result["intermediateYears"],[2022,2023])
        self.assertIn("recent_world_total_excludes_US",result["reasons"])
        self.assertFalse(result["spliceApproved"])
        doc["rows"][0][6]="kilograms"
        with self.assertRaises(ValueError):m.compare_recent("lithium",hist,doc)
    def test_actual_contract_shape_in_memory(self):
        b=Workbook();s=b.active;s.title="Lithium statistics"
        for row in fixture():s.append(row)
        f=io.BytesIO();b.save(f);raw=f.getvalue()
        with patch.dict(m.PINS,{"lithium":m.hashlib.sha256(raw).hexdigest()}):
            result=m.normalize(raw,"lithium")
        self.assertEqual(result["series"],9)
        self.assertEqual(result["numericCells"],122*7)
        self.assertEqual(result["numericCells"],result["discoveredNumericCells"])
        self.assertEqual(result["yearCells"],122*9)
        self.assertFalse(result["archiveWritten"]);self.assertEqual(result["admittedObservations"],0)
if __name__=="__main__":unittest.main()
