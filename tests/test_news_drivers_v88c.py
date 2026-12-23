import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from news_quality import annotate,summary
from news_drivers import classify_events, private_event_candidate


def private_rows(rows):
    return [private_event_candidate(row) for row in annotate(rows)]



class Drivers(unittest.TestCase):
    def row(self,title,**fields):
        return {"id":title,"headline":title,"ticker":"FRO.OL","name":"Frontline","type":"news","match":"name_mentioned","published":"2026-11-18T10:00:00Z","url":"https://example.com/news",**fields}
    def test_ambiguous_mentions_retained_but_excluded(self):
        rows=annotate([self.row("Llamau warns Welsh budget risks frontline homelessness services"),self.row("Frontline PLC reports tanker rates and quarterly results"),self.row("Actor drives a Porsche",ticker="P911.DE",name="Porsche")])
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[0]["relevance"],"review")
        self.assertEqual(rows[0]["driverTags"],[])
        self.assertEqual(rows[2]["relevance"],"review")
        self.assertEqual({r["driver"] for r in rows[1]["driverTags"]},{"numbers","prices"})
    def test_sec_forms_not_inferred(self):
        base={"ticker":"NVDA","name":"NVIDIA","type":"disclosure","match":"issuer_code","sourceFeed":"sec_edgar"}
        rows=annotate([self.row("Quarterly report (10-Q)",**base,form="10-Q",sourceAccession="a"),self.row("Current report (8-K)",**base,form="8-K",sourceAccession="b")])
        self.assertEqual(rows[0]["driverTags"][0]["basis"],"periodic SEC report")
        self.assertEqual(rows[1]["driverTags"],[])
        self.assertEqual(summary(rows)["driverClassification"]["classified"],1)
    def test_multi_topic_evidence(self):
        row=annotate([self.row("Mowi harvest volumes rise amid salmon prices and sea lice",ticker="MOWI.OL",name="Mowi")])[0]
        self.assertEqual({r["driver"] for r in row["driverTags"]},{"operations","prices","risk"})
        self.assertEqual(row["driverVersion"],1)


    def test_public_annotation_strips_candidate_fields_even_on_replay(self):
        row = self.row("Frontline sells its entire stake", eventTypes=[{}], eventTaxonomyVersion=1)
        public = annotate([row])[0]
        self.assertNotIn("eventTypes", public)
        self.assertNotIn("eventTaxonomyVersion", public)
        self.assertIn("eventTypes", row)

    def test_avoid_unrelated_and_tentative_events(self):
        for headline, kind in [
            ("PC software upgrade available", "analyst_rating_revision"),
            ("Upgrading appliances at home", "analyst_rating_revision"),
            ("Potential deal if owner sells entire stake", "major_holder_exit"),
            ("Owner sold a partial stake", "major_holder_exit"),
            ("Chairman closely associated with sponsor", "pdmr_associated_entity_trade"),
            ("Risk associated with shares sold overseas", "pdmr_associated_entity_trade"),
            ("PDMR appointed to board", "pdmr_trade"),
        ]:
            with self.subTest(headline=headline):
                found = classify_events({"relevance": "strong"}, headline)
                self.assertNotIn(kind, {event["type"] for event in found})

    def test_instabank_block_sale_is_structured_without_inference(self):
        row = self.row("Kistefos sells its entire 23.7% stake in Instabank through an accelerated bookbuilding sale of existing shares", ticker="INSTA.OL", name="Instabank")
        item = private_rows([row])[0]
        types = {x["type"] for x in item["eventTypes"]}
        self.assertTrue({"accelerated_bookbuild", "major_holder_exit", "block_sale"} <= types)
        self.assertEqual(item["eventTaxonomyVersion"], 1)
        self.assertTrue(all("basis" in x for x in item["eventTypes"]))

    def test_pdmr_associated_entity_trade_is_distinguished(self):
        row = self.row("Instabank: mandatory notification of trade by primary insider; company closely associated with chairman buys shares", ticker="INSTA.OL", name="Instabank")
        item = private_rows([row])[0]
        types = {x["type"] for x in item["eventTypes"]}
        self.assertTrue({"pdmr_trade", "pdmr_associated_entity_trade"} <= types)

    def test_tier_two_correction_is_not_misclassified_as_at1(self):
        row = self.row("Instabank correction: successful issuance of subordinated Tier 2 bonds", ticker="INSTA.OL", name="Instabank")
        item = private_rows([row])[0]
        types = {x["type"] for x in item["eventTypes"]}
        self.assertIn("bond_t2", types)
        self.assertIn("disclosure_correction", types)
        self.assertNotIn("bond_at1", types)

    def test_at1_and_analyst_revisions_are_separate_event_types(self):
        rows = private_rows([
            self.row("Instabank successful issuance of Additional Tier 1 AT1 bonds", ticker="INSTA.OL", name="Instabank"),
            self.row("SB1 upgrades Instabank to Buy and raises its price target", ticker="INSTA.OL", name="Instabank"),
        ])
        self.assertIn("bond_at1", {x["type"] for x in rows[0]["eventTypes"]})
        self.assertNotIn("bond_t2", {x["type"] for x in rows[0]["eventTypes"]})
        self.assertTrue({"analyst_rating_revision", "analyst_target_revision"} <=
                        {x["type"] for x in rows[1]["eventTypes"]})

    def test_review_only_records_do_not_receive_event_classifications(self):
        row = self.row("Kistefos sells its entire stake through an accelerated bookbuild", relevance="review")
        item = private_rows([row])[0]
        self.assertEqual(item["eventTypes"], [])


    def test_nordic_language_event_aliases(self):
        headlines = [
            ("Instabank: riktad emission announced", {"placement"}),
            ("Instabank: närstående företag köper aktier", {"pdmr_associated_entity_trade"}),
            ("Instabank: rättelse av Tier 2 obligationer", {"disclosure_correction", "bond_t2"}),
            ("Instabank: SB1 höjer rekommendation och riktkurs", {"analyst_rating_revision", "analyst_target_revision"}),
            ("Instabank: accelerated bookbuilding", {"accelerated_bookbuild"}),
        ]
        for headline, expected in headlines:
            with self.subTest(headline=headline):
                found = {e["type"] for e in classify_events({"relevance": "strong"}, headline)}
                self.assertTrue(expected <= found)


    def test_event_taxonomy_does_not_classify_unrelated_or_review_headlines(self):
        rows = private_rows([
            self.row("A football club announces a new manager", ticker="FRO.OL", name="Frontline"),
            self.row("A football club announces a new manager", ticker="FRO.OL", name="Frontline", relevance="review"),
        ])
        self.assertEqual(rows[0]["eventTypes"], [])
        self.assertEqual(rows[1]["eventTypes"], [])
