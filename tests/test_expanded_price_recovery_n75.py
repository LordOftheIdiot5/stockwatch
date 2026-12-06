import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from expanded_price_recovery_n75 import parse
def table(headers,rows):
    return "<table><tr>"+"".join("<th>"+x+"</th>" for x in headers)+"</tr>"+"".join("<tr>"+"".join("<td>"+str(x)+"</td>" for x in row)+"</tr>" for row in rows)+"</table>"
def fixture():
    base={"schemaVersion":1,"records":[{"id":"a","name":"A","mic":"XOSL"},{"id":"b","name":"B","mic":"XOSL"}]}
    extra={"schemaVersion":1,"baselineCount":2,"records":[{"id":"grid:XETR:C","name":"C","mic":"XETR","baselineMember":False}]}
    html="<p>Combined dated coverage: 2 / 3 · 1 unique additional listings from current Nasdaq/Euronext/Aquis/Cboe snapshots beyond 1 existing dated listings. Not a completed-session freshness count.</p>"
    html+=table(["Market","Listings","Covered","Remaining","ISIN mapping available","Mapping needed"],[["XOSL",2,2,0,0,0],["XETR",1,0,1,1,0]])
    html+=table(["Source","Eligible listings","Additional to baseline","Exclusive"],[["Nasdaq",0,0,0],["Euronext",1,1,0],["Aquis",0,0,0],["Cboe",1,1,0]])
    html+=table(["Listing","Primary MIC","Inventory ID","Next identity step"],[["C","XETR","grid:XETR:C","ISIN mapping available"]])
    return html,base,extra
class ExpandedQueueTests(unittest.TestCase):
    def test_scope_and_overlap(self):
        report=parse(*fixture())
        self.assertEqual((report["covered"],report["remaining"]),(2,1))
        self.assertEqual(report["byCohort"]["expansion"]["remaining"],1)
        self.assertEqual(report["missing"][0]["id"],"grid:XETR:C")
        self.assertTrue(report["missing"][0]["identityMappingAvailable"])
    def test_fail_closed(self):
        html,base,extra=fixture()
        for a,b in (("2 / 3","2 / 4"),("grid:XETR:C","unknown"),("ISIN mapping available</td>","Exact ISIN mapping needed</td>"),("<td>XETR</td><td>grid:","<td>XOSL</td><td>grid:")):
            with self.subTest(a=a),self.assertRaises(ValueError):parse(html.replace(a,b),base,extra)
        extra["records"][0]["id"]="a"
        with self.assertRaises(ValueError):parse(html,base,extra)
class ReviewedMarketTests(unittest.TestCase):
    def test_reviewed_oslo_market_is_known(self):
        from expanded_price_recovery_n75 import reviewed_mics
        r=reviewed_mics()
        self.assertEqual(r.get("registry:XOSL:BBG00BVLQCB7"),"MERK")
        self.assertTrue(set(r.values())<={"XOSL","MERK","XOAS"})
if __name__=="__main__":unittest.main()
