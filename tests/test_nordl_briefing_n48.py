import sys,unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nordl_briefing_n48 as b

class BriefingTests(unittest.TestCase):
    def setUp(self):
        self.as_of=date(2026,12,2)
        self.stock={"generated":"2026-12-02T12:00:00Z","summary":{"listings":2,"priced":1,"missingPrice":1,"sector":2,"sectorEditorialCandidates":1,"fundamentals":0},
                    "records":[{"id":"a","priceDate":"2026-12-01"},{"id":"b","priceDate":None}]}
        self.freight={"source":{"status":"ok"},"series":[{"key":"test","route":"Example route","frequency":"weekly","unit":"index, 2017 = 100","period":"2026-11-25","value":110,"sourceUrl":b.FREIGHT,
                "history":[{"date":"2026-11-18","value":100},{"date":"2026-11-25","value":110}]}]}
        self.energy={"reservoirs":{"year":2026,"week":48,"zones":{"NO2":{"fill":0.48,"normal":0.8,"capacityTwh":34.04,"years":31}}}}
        self.leivro={"schema_version":1,"collections":[{"id":"a","status":"validated_published_snapshot","record_count":5},{"id":"b","status":"unavailable","record_count":7}],
                     "equipment_source_categories_completed":1,"equipment_source_records":3,"identity_summary":{"verified_cross_source_skus":0},"commercial_readiness":{"approved_price_policy_products":0}}
    def report(self):
        return b.build(self.stock,self.freight,self.energy,self.leivro,self.as_of)
    def test_completed_week_and_source_period(self):
        r=self.report();w=r["weekly"]
        self.assertEqual((w["start"],w["end"]),("2026-11-23","2026-11-29"))
        self.assertEqual(w["freight"][0]["changePct"],10)
        self.assertEqual(w["reservoirs"][0]["changePp"],-32)
        self.assertEqual(r["daily"]["leivro"]["sourceEntries"],8)
        self.assertEqual(r["daily"]["stockwatch"]["datedPrices"],1)
        self.assertEqual(r["publication"],"review_candidate_only")
    def test_missing_weekly_baseline_not_zero(self):
        self.freight["series"][0]["history"].pop(0)
        self.assertIsNone(self.report()["weekly"]["freight"][0]["changePct"])
    def test_bad_inventory_not_published_as_zero(self):
        self.stock["summary"]["priced"]=0
        r=self.report()
        self.assertIsNone(r["daily"]["stockwatch"])
        self.assertIn("stockwatch",r["unavailable"])
    def test_previous_week_reservoir_not_in_current_week(self):
        self.energy["reservoirs"]["week"]=47
        self.assertEqual(self.report()["weekly"]["reservoirs"],[])
    def test_html_escapes_route(self):
        self.freight["series"][0]["route"]="<script>alert(1)</script>"
        page=b.render(self.report())
        self.assertNotIn("<script>",page)
        self.assertIn("&lt;script&gt;",page)
        self.assertIn("noindex",page)
    def test_grid_evidence_dates_and_identity(self):
        theme=self.report()["themes"][0]
        self.assertEqual(len(theme["evidence"]),8)
        self.assertEqual(theme["completedWeekEvidence"],[])
        self.assertEqual(theme["evidence"][0]["id"],"us-doe-distribution")
        self.assertTrue(all(r["identityStatus"]=="candidate_not_joined" for r in theme["evidence"]))
        astor=next(r for r in theme["evidence"] if r["id"]=="astor-us-contract")
        self.assertEqual((astor["eventDate"],astor["date"]),("2026-03-24","2026-03-25"))
        hitachi=next(r for r in theme["evidence"] if r["id"]=="hitachi-ms")
        self.assertIsNone(hitachi["entities"][0]["listingHint"])
        self.assertEqual(hitachi["entities"][1]["listingHint"],"TSE:6501")
    def test_grid_not_retroactively_available(self):
        as_of=date(2026,12,1)
        start,end=b.complete_week(as_of)
        self.assertEqual(b.grid_theme(as_of,start,end)["evidence"],[])
    def test_grid_render_has_sources_and_caveats(self):
        page=b.render(self.report())
        self.assertIn('id="grid"',page)
        self.assertIn("https://www.kap.org.tr/tr/Bildirim/1575359",page)
        self.assertIn("neither realized revenue nor profit",page)
    def test_live_coverage_separate_from_inventory(self):
        html="<p><strong>Combined dated coverage: 2 / 2</strong> · 1 unique additional listings from current Nasdaq/Euronext snapshots beyond 1 existing dated listings. Not a completed-session freshness count.</p>"
        r=b.build(self.stock,self.freight,self.energy,self.leivro,self.as_of,live_html=html,observed_at="2026-12-02T13:00:00+00:00",public_aggregate=True)
        self.assertEqual(r["publication"],"public_aggregate_noindex")
        self.assertEqual(r["daily"]["stockwatch"]["datedPrices"],1)
        self.assertEqual(r["daily"]["currentPriceCoverage"]["combined"],2)
        self.assertIn("Combined current-only price coverage",b.render(r))
        self.assertIn("noindex",b.render(r))
        self.assertNotIn("REVIEW CANDIDATE",b.render(r))
    def test_primary_coverage_reconciles_and_explains_subset(self):
        html="<p><strong>Combined dated coverage: 2 / 2</strong> · 1 unique additional listings from current Nasdaq/Euronext snapshots beyond 1 existing dated listings. Not a completed-session freshness count.</p>"
        r=b.build(self.stock,self.freight,self.energy,self.leivro,self.as_of,live_html=html,observed_at="2026-12-02T13:00:00+00:00",public_aggregate=True)
        page=b.render(r)
        self.assertIn('class="coverage-primary"',page)
        self.assertLess(page.index("Combined current-only price coverage"),page.index("Stockwatch inventory dated prices"))
        self.assertIn("1 local dated listings + 1 unique additional source observations · 0 still missing",page)
        self.assertIn("Local inventory subset, not combined coverage",page)
        self.assertIn("not archived history or a completed-session count",page)
        self.assertNotIn('class="coverage-primary"',b.render(self.report()))
    def test_live_coverage_wrong_baseline_is_unavailable(self):
        html="<p><strong>Combined dated coverage: 2 / 3</strong> · 1 unique additional listings from current Nasdaq/Euronext snapshots beyond 1 existing dated listings. Not a completed-session freshness count.</p>"
        r=b.build(self.stock,self.freight,self.energy,self.leivro,self.as_of,live_html=html,observed_at="2026-12-02T13:00:00+00:00")
        self.assertIsNone(r["daily"]["currentPriceCoverage"])
        self.assertIn("currentPriceCoverage",r["unavailable"])
    def test_us_grid_aggregate_no_raw_hours(self):
        core=["CISO","ERCO","ISNE","MISO","NYIS","PJM","SWPP"]
        d={"schemaVersion":1,"source":"U.S. Energy Information Administration, Form EIA-930","dataStatus":"preliminary_reported_values","methodologyUrl":b.EIA_METHOD,"rightsUrl":b.EIA_RIGHTS,"units":{"hourly":"MW","dailyEnergy":"MWh"},"date":"2026-11-30","retrievedAt":"2026-12-02T12:00:00+00:00","authorityCount":7,"coreCount":7,
            "authorities":[{"code":c,"name":c,"date":"2026-11-30","hours":24,"coreMarket":True,"peakDemandMW":1000,"demandMWh":20000,"generationMWh":21000,"hourly":[1]} for c in core]}
        r=b.build(self.stock,self.freight,self.energy,self.leivro,self.as_of,us_grid=d)
        self.assertEqual(len(r["daily"]["usGrid"]["core"]),7)
        self.assertNotIn("hourly",r["daily"]["usGrid"]["core"][0])
        self.assertIn("No national total",b.render(r))
        d["date"]="2026-11-01"
        self.assertIsNone(b.build(self.stock,self.freight,self.energy,self.leivro,self.as_of,us_grid=d)["daily"]["usGrid"])
    def test_live_wording_with_all_current_sources(self):
        # The coverage page names LSEG and TRADEcho since they were connected; Marketstack may follow.
        for sources in ("Nasdaq/Euronext/Aquis/Cboe/LSEG/TRADEcho","Nasdaq/Euronext/Aquis/Cboe/LSEG/TRADEcho/Marketstack"):
            html=f"<p><strong>Combined dated coverage: 2 / 2</strong> · 1 unique additional listings from current {sources} snapshots beyond 1 existing dated listings. Not a completed-session freshness count.</p>"
            r=b.build(self.stock,self.freight,self.energy,self.leivro,self.as_of,live_html=html,observed_at="2026-12-02T13:00:00+00:00")
            self.assertEqual(r["daily"]["currentPriceCoverage"]["combined"],2,sources)
    def test_expanded_inventory_reconciles_live_coverage(self):
        extra={"schemaVersion":1,"baselineCount":2,"reviewed":"2026-12-02","records":[{"id":"c","baselineMember":False,"priceDate":None,"priceStatus":"not_connected"}]}
        html="<p><strong>Combined dated coverage: 3 / 3</strong> · 2 unique additional listings from current Nasdaq/Euronext/Aquis/Cboe snapshots beyond 1 existing dated listings. Not a completed-session freshness count.</p>"
        r=b.build(self.stock,self.freight,self.energy,self.leivro,self.as_of,live_html=html,observed_at="2026-12-02T13:00:00+00:00",expansion=extra)
        stock=r["daily"]["stockwatch"]
        self.assertEqual((stock["listings"],stock["datedPrices"],stock["missingPrices"]),(3,1,2))
        self.assertEqual(stock["originalInventory"]["listings"],2)
        self.assertEqual(r["daily"]["currentPriceCoverage"]["combined"],3)
        self.assertIn("3/3",b.render(r))
        self.assertIn("original inventory only",b.render(r))
        extra["records"][0]["id"]="a"
        with self.assertRaises(ValueError):b.coverage(self.stock,self.as_of,extra)
    def test_price_recovery_review_aggregates(self):
        from test_expanded_price_recovery_n75 import fixture
        html,stock,extra=fixture()
        stock.update(generated=self.stock["generated"],summary=self.stock["summary"])
        stock["records"][0]["priceDate"]="2026-12-01"
        extra["reviewed"]="2026-12-02"
        extra["records"][0].update(priceDate=None,priceStatus="not_connected")
        def build(body,public=False):
            return b.build(stock,self.freight,self.energy,self.leivro,self.as_of,live_html=body,observed_at="2026-12-02T13:00:00+00:00",expansion=extra,public_aggregate=public)
        report=build(html);g=report["daily"]["priceRecovery"]
        self.assertEqual((g["remaining"],g["mappingAvailable"],g["mappingNeeded"]),(1,1,0))
        self.assertEqual(g["byVenue"],[{"mic":"XETR","remaining":1,"mapped":1,"unmapped":0}])
        self.assertNotIn("missing",g)
        self.assertNotIn("grid:XETR:C",str(g))
        self.assertIn('id="price-recovery"',b.render(report))
        bad=build(html.replace("grid:XETR:C","unknown"))
        self.assertIsNone(bad["daily"]["priceRecovery"])
        self.assertEqual(bad["daily"]["currentPriceCoverage"]["combined"],2)
        self.assertIn("priceRecovery",bad["unavailable"])
        import re
        from unittest.mock import patch
        for match in re.finditer(r"<table>.*?</table>",html):
            broken=build(html[:match.start()]+"<table></table>"+html[match.end():])
            self.assertIsNone(broken["daily"]["priceRecovery"])
            self.assertEqual(broken["daily"]["currentPriceCoverage"]["combined"],2)
        with patch("expanded_price_recovery_n75.reviewed_mics",side_effect=OSError("fixture")):
            broken=build(html)
            self.assertIsNone(broken["daily"]["priceRecovery"])
            self.assertEqual(broken["daily"]["currentPriceCoverage"]["combined"],2)
        self.assertIsNotNone(build(html.replace("/Cboe snapshots","/Cboe/LSEG/TRADEcho/Marketstack snapshots"))["daily"]["priceRecovery"])
        public=build(html,True)
        self.assertNotIn("priceRecovery",public["daily"])
        self.assertNotIn('id="price-recovery"',b.render(public))
    def test_graph_review_only_render(self):
        from nordl_evidence_graph_n75 import graph
        root=Path(__file__).resolve().parents[1]/"data"
        import json
        docs=[json.loads((root/p).read_text()) for p in ("grid-evidence-registry-v1.json","grid-listing-expansion-v1.json","listing-coverage-v1.json")]
        g=graph(*docs,max(date(2026,12,4),date.fromisoformat(docs[1]["reviewed"]),date.fromisoformat(docs[0]["reviewed"])))
        d=self.report()
        html=b.render(d,graph_preview=g)
        self.assertIn('id="evidence-graph"',html)
        self.assertEqual(html.count('class="graph-story"'),5)
        self.assertEqual(html.count('data-link-status="unresolved"'),2)
        self.assertIn("documented operating subsidiary",html)
        self.assertIn("Identity review required — no listing edge",html)
        self.assertIn("5 stories · 3 source-linked · 2 unresolved",html)
        d["publication"]="public_aggregate_noindex"
        public=b.render(d,graph_preview=g)
        self.assertNotIn('id="evidence-graph"',public)
        self.assertNotIn('class="graph-story"',public)
    def test_public_paths_explicit_scope(self):
        from nordl_evidence_graph_n75 import graph,public_projection
        import json,copy
        root=Path(__file__).resolve().parents[1]/"data"
        docs=[json.loads((root/p).read_text()) for p in ("grid-evidence-registry-v1.json","grid-listing-expansion-v1.json","listing-coverage-v1.json")]
        as_of=max(date(2026,12,4),date.fromisoformat(docs[1]["reviewed"]),date.fromisoformat(docs[0]["reviewed"]))
        g=graph(*docs,as_of);pub=public_projection(g,as_of)
        self.assertEqual(len(pub["stories"]),3)
        self.assertEqual(sum(len(s["steps"]) for s in pub["stories"]),4)
        raw=json.dumps(pub)
        for forbidden in ("candidateReference","identityStatus","NKT.CO","IFX.DE","isin","mic","review_candidate_only"):
            self.assertNotIn(forbidden,raw)
        d=self.report();d["publication"]="public_aggregate_noindex"
        page=b.render(d,public_paths=pub)
        self.assertEqual(page.count('class="public-path"'),3)
        self.assertNotIn('id="evidence-graph"',page)
        self.assertNotIn('data-link-status=',page)
        self.assertNotIn("REVIEW CANDIDATE",page)
        self.assertNotIn('id="public-evidence-paths"',b.render(d,graph_preview=g))
        changed=copy.deepcopy(g)
        next(x for x in changed["edges"] if x["kind"]=="issuer_disclosed_event")["source"]="https://example.com/changed"
        with self.assertRaises(ValueError):public_projection(changed,as_of)
    def test_unavailable_graph_preview(self):
        self.assertIn("No eligible graph available",b.render(self.report()))
    def test_research_journey_dates_missingness_and_private_boundary(self):
        self.freight["series"][0]["history"].pop(0)
        d=self.report()
        page=b.render(d)
        self.assertIn('aria-label="Briefing sections"',page)
        self.assertIn('2026-11-23 to 2026-11-29',page)
        self.assertIn("Unavailable — no comparable baseline",page)
        self.assertNotIn("Unavailable%",page)
        self.assertIn('tabindex="0" role="region"',page)
        d["publication"]="public_aggregate_noindex"
        page=b.render(d)
        self.assertNotIn('id="sentinel-crypto-coverage"',page)
        self.assertNotIn('id="price-recovery"',page)
        self.assertNotIn('id="evidence-graph"',page)
        self.assertIn("noindex",page)
if __name__=="__main__":unittest.main()
