import sys,unittest,copy
from datetime import datetime,timezone,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from expanded_price_recovery_n75 import parse,reconcile_summary,recovery_actions
def table(headers,rows):
    return "<table><tr>"+"".join("<th>"+x+"</th>" for x in headers)+"</tr>"+"".join("<tr>"+"".join("<td>"+str(x)+"</td>" for x in row)+"</tr>" for row in rows)+"</table>"
def fixture():
    base={"schemaVersion":1,"records":[{"id":"a","name":"A","mic":"XOSL","priceDate":"2026-12-01"},{"id":"b","name":"B","mic":"XOSL"}]}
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
    def test_empty_tables_fail_with_validation_error(self):
        import re
        html,base,extra=fixture()
        tables=list(re.finditer(r"<table>.*?</table>",html))
        self.assertEqual(len(tables),3)
        for match in tables:
            malformed=html[:match.start()]+"<table></table>"+html[match.end():]
            with self.subTest(table=match.start()),self.assertRaisesRegex(ValueError,"coverage page contract"):
                parse(malformed,base,extra,reviewed={})
    def test_duplicate_headline_fails_closed(self):
        html,base,extra=fixture()
        headline=html[:html.index("</p>")+4]
        for duplicate in (headline,headline.replace("2 / 3","1 / 3")):
            with self.subTest(duplicate=duplicate),self.assertRaisesRegex(ValueError,"duplicate coverage headline"):
                parse(duplicate+html,base,extra,reviewed={})
    def test_baseline_identity_and_venue_distribution(self):
        html,base,extra=fixture()
        shifted=html.replace("<td>XOSL</td><td>2</td><td>2</td><td>0</td><td>0</td><td>0</td>","<td>XOSL</td><td>2</td><td>1</td><td>1</td><td>1</td><td>0</td>").replace("<td>XETR</td><td>1</td><td>0</td><td>1</td><td>1</td><td>0</td>","<td>XETR</td><td>1</td><td>1</td><td>0</td><td>0</td><td>0</td>").replace("<td>C</td><td>XETR</td><td>grid:XETR:C</td>","<td>A</td><td>XOSL</td><td>a</td>")
        with self.assertRaisesRegex(ValueError,"dated baseline listing marked missing"):
            parse(shifted,base,extra,reviewed={})
        wrong=html.replace("<td>XOSL</td><td>2</td><td>2</td>","<td>XOSL</td><td>1</td><td>1</td>").replace("<td>XETR</td><td>1</td><td>0</td>","<td>XETR</td><td>2</td><td>1</td>")
        with self.assertRaisesRegex(ValueError,"venue inventory mismatch"):
            parse(wrong,base,extra,reviewed={})
        for value in ("2026-02-30","2026-12-03",None):
            candidate=copy.deepcopy(base);candidate["records"][0]["priceDate"]=value
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,"baseline identity count"):
                parse(html,candidate,extra,reviewed={},as_of=datetime(2026,12,2).date())
        # Valid review override of a covered original listing.
        override=html.replace("<td>XOSL</td><td>2</td><td>2</td><td>0</td><td>0</td><td>0</td></tr>","<td>XOSL</td><td>1</td><td>1</td><td>0</td><td>0</td><td>0</td></tr><tr><td>MERK</td><td>1</td><td>1</td><td>0</td><td>0</td><td>0</td></tr>")
        self.assertEqual(parse(override,base,extra,reviewed={"a":"MERK"})["covered"],2)
    def test_marketstack_headline(self):
        html,base,extra=fixture()
        html=html.replace("/Cboe snapshots","/Cboe/LSEG/TRADEcho/Marketstack snapshots")
        self.assertEqual(parse(html,base,extra,reviewed={})["remaining"],1)
class ExpandedSummaryTests(unittest.TestCase):
    def setUp(self):
        self.report=parse(*fixture(),reviewed={})
        self.now=datetime(2026,12,7,17,0,tzinfo=timezone.utc)
        self.summary={"schemaVersion":2,"cohort":"expanded-research","universe":3,"covered":2,"baseline":1,"additional":1,"remaining":1,"checkedAt":self.now.isoformat(),"original":{"universe":2,"covered":2,"remaining":0},"expansion":{"listings":1,"covered":0,"remaining":1},"sourceCounts":[{"source":r["source"],"observations":r["observations"],"exclusive":r["exclusive"]} for r in self.report["sources"]]}
    def test_exact_queue_summary_match(self):
        self.assertTrue(reconcile_summary(self.summary,self.report,self.now)["exactQueueMatch"])
        reordered=copy.deepcopy(self.summary);reordered["sourceCounts"].reverse()
        self.assertTrue(reconcile_summary(reordered,self.report,self.now)["exactQueueMatch"])
    def test_wrong_totals_scope_and_source_counts(self):
        for k,v in (("schemaVersion",True),("cohort","original-500"),("covered",3),("remaining",True),("baseline",2),("universe",500)):
            d=copy.deepcopy(self.summary);d[k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):reconcile_summary(d,self.report,self.now)
        for key in ("original","expansion"):
            d=copy.deepcopy(self.summary);d[key]["covered"]+=1
            with self.subTest(key=key),self.assertRaises(ValueError):reconcile_summary(d,self.report,self.now)
        for mutation in ("duplicate","missing","wrong_count","wrong_exclusive"):
            d=copy.deepcopy(self.summary)
            if mutation=="duplicate":d["sourceCounts"].append(d["sourceCounts"][0])
            elif mutation=="missing":d["sourceCounts"].pop()
            elif mutation=="wrong_count":d["sourceCounts"][0]["observations"]+=1
            else:d["sourceCounts"][1]["exclusive"]=1
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):reconcile_summary(d,self.report,self.now)
    def test_invalid_freshness(self):
        for stamp in ("not-a-date",None,(self.now-timedelta(minutes=16)).isoformat(),(self.now+timedelta(minutes=3)).isoformat(),"2026-12-07T17:00:00"):
            d=copy.deepcopy(self.summary);d["checkedAt"]=stamp
            with self.subTest(stamp=stamp),self.assertRaises(ValueError):reconcile_summary(d,self.report,self.now)

class RecoveryActionTests(unittest.TestCase):
    def test_paused_source_does_not_authorize_retry(self):
        report=parse(*fixture(),reviewed={})
        actions=recovery_actions(report,{"state":"Collector paused","eligible":0})
        nasdaq=next(x for x in actions["sources"] if x["source"]=="Nasdaq")
        self.assertEqual(nasdaq["state"],"collector_paused")
        self.assertEqual(nasdaq["next"],"read_private_pause_receipt_before_any_retry")
        self.assertEqual(actions["identityMappedMissing"],1)
        self.assertEqual(actions["identityUnmappedMissing"],0)
    def test_zero_is_not_outage(self):
        report=parse(*fixture(),reviewed={})
        report["sources"].append({"source":"Marketstack","observations":0})
        actions=recovery_actions(report,{"state":"unavailable"},{"status":"awaiting_first_publication","rows":[]})
        source={x["source"]:x for x in actions["sources"]}
        self.assertEqual(source["Nasdaq"]["state"],"no_eligible_observations")
        self.assertEqual(source["Marketstack"]["next"],"verify_first_publication_and_existing_provider_key_entitlement")
        self.assertEqual(source["Euronext"]["state"],"eligible_observations_present")

class ReviewedMarketTests(unittest.TestCase):
    def test_reviewed_oslo_market_is_known(self):
        from expanded_price_recovery_n75 import reviewed_mics
        r=reviewed_mics()
        self.assertEqual(r.get("registry:XOSL:BBG00BVLQCB7"),"MERK")
        self.assertTrue(set(r.values())<={"XOSL","MERK","XOAS"})
class ConfiguredRecoveryRoutesTests(unittest.TestCase):
    def test_exact_intersections_and_overlap(self):
        from expanded_price_recovery_n75 import configured_recovery_routes
        report={"remaining":4,"missing":[{"id":i,"mic":mic,"cohort":"original","identityMappingAvailable":True} for i,mic in (("a","XOSL"),("b","XCSE"),("c","XHEL"),("d","XSWX"))]}
        ms={"schemaVersion":1,"records":[{"listingId":"a","mic":"XOSL"},{"listingId":"d","mic":"XPAR"},{"listingId":"covered","mic":"XOSL"}]}
        nd={"schemaVersion":1,"records":[{"listingId":"a","mic":"XOSL"},{"listingId":"b","mic":"XCSE"}]}
        tc={"schemaVersion":1,"listingIds":["b","c"]}
        result=configured_recovery_routes(report,ms,tc,nd)
        self.assertEqual(result["missingWithConfiguredTarget"],3)
        self.assertEqual(result["missingWithoutConfiguredTarget"],1)
        self.assertEqual(result["missingRouteCounts"],{"Marketstack":1,"Nasdaq_fixed":2,"TRADEcho_stable":1,"TRADEcho_stable_reference_review":1})
        self.assertEqual(sum(result["overlapGroups"].values()),4)
        self.assertEqual(result["rows"][-1]["configuredRoutes"],[])
        self.assertNotIn("price",str(result["rows"]))
    def test_reject_duplicate_and_wrong_scope(self):
        from expanded_price_recovery_n75 import configured_recovery_routes
        report=parse(*fixture(),reviewed={})
        empty={"schemaVersion":1,"records":[]}
        with self.assertRaises(ValueError):configured_recovery_routes(report,empty,{"schemaVersion":1,"listingIds":["a","a"]},empty)
        with self.assertRaises(ValueError):configured_recovery_routes(dict(report,remaining=2),empty,{"schemaVersion":1,"listingIds":[]},empty)
        duplicate={"schemaVersion":1,"records":[{"listingId":"a","mic":"XOSL"}]*2}
        with self.assertRaises(ValueError):configured_recovery_routes(report,duplicate,{"schemaVersion":1,"listingIds":[]},empty)
if __name__=="__main__":unittest.main()
