import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import find_onboarding_suggestions as f  # noqa: E402

IDX = {"keys": {"DOF", "ORSTED", "AIRBUS", "INTEGRATED WIND SOLUTIONS X"}, "firsts": {"DOF", "ORSTED", "AIRBUS"},
       "isins": {"NO0000000001"}, "tickers": {"IWS.OL", "DOFG.OL"}, "roots": {"IWS", "DOFG"}}


def item(headline, ticker="DOFG.OL", name="DOF", url=None, published="2026-12-01", tier="named_reference"):
    return {"headline": headline, "ticker": ticker, "name": name, "url": url or "https://x.test/" + str(abs(hash(headline))),
            "published": published, "identityTier": tier}


class FakeNet:
    """Answers GLEIF and OpenFIGI from a small table, counts calls."""

    def __init__(self, leis):
        self.leis, self.calls = leis, []

    def call(self, url, body=None):
        self.calls.append(url)
        if "lei-records?" in url:
            for name, rec in self.leis.items():
                if name.replace(" ", "+") in url or name.replace(" ", "%20") in url:
                    return {"data": [rec["record"]]}
            return {"data": []}
        if "fuzzycompletions" in url:
            return {"data": []}
        if url.endswith("/isins?page%5Bsize%5D=100"):
            lei = url.split("/lei-records/")[1].split("/")[0]
            rec = next(r for r in self.leis.values() if r["record"]["id"] == lei)
            return {"data": [{"attributes": {"isin": x}} for x in rec["isins"]]}
        if url == f.OPENFIGI:
            return [{"data": [{"securityType2": "Common Stock"}]} for _ in body]
        raise AssertionError(url)


def lei(lei_id, name, country, reg=None, isins=()):
    return {"record": {"id": lei_id, "attributes": {"entity": {"legalName": {"name": name}, "status": "ACTIVE",
            "legalAddress": {"country": country}, "registeredAs": reg}}}, "isins": list(isins)}


class Mentions(unittest.TestCase):
    def test_rating_headline_is_not_an_issuer(self):
        self.assertIsNone(f.clean("Broker Europe Upgrades Example AB"))
        self.assertEqual(f.clean("Example AB"), ("Example AB","EXAMPLE"))

    def test_leading_legal_match_carries_registration_status(self):
        rec = lei("fixture","Example AB","SE","123456")
        rec["record"]["attributes"]["registration"] = {"status":"LAPSED"}
        found = f.resolve(FakeNet({"Example":rec}), {"name":"Example AB","key":"EXAMPLE"}, IDX)
        self.assertEqual(found["registrationStatus"],"LAPSED")
        self.assertEqual(found["status"],"needs_human")

    def test_finds_untracked_counterparty_and_skips_tracked_names(self):
        items = [item("DOF Group ASA – Awarded subsea contract by Amplitude Energy Limited"),
                 item("Orsted A/S : Ørsted wins a prize", ticker="ORSTED.CO", name="Ørsted"),
                 item("Integrated Wind Solutions ASA: Ex-dividend NOK 1.00 today", ticker="IWS.OL", name="IWS")]
        found = f.mentions(items, IDX, "2026-09-01")
        self.assertEqual(list(found), ["AMPLITUDE ENERGY"])
        self.assertEqual(found["AMPLITUDE ENERGY"]["score"], 1.0)

    def test_headline_words_are_cut_and_ampersand_kept(self):
        self.assertEqual(f.clean("Announces Acquisition Of Deca Cables Inc."), ("Deca Cables Inc.", "DECA CABLES"))
        self.assertEqual(f.clean("Co KGaA"), None)
        got = f.mentions([item("Daldrup & Söhne AG wins drilling order", ticker="4DS.DE", name="Daldrup & Söhne")], IDX, "2026-09-01")
        self.assertEqual(got, {})

    def test_collision_articles_weigh_less_and_old_or_caps_are_ignored(self):
        items = [item("Saputo Inc. (TSX:SAP) announces a share buyback", ticker="SAP.DE", name="SAP"),
                 item("OLD NEWS FROM BIG CORP INC", published="2026-12-01"),
                 item("Kistos Holdings PLC completes acquisition", published="2025-01-01")]
        found = f.mentions(items, IDX, "2026-09-01")
        self.assertEqual(list(found), ["SAPUTO"])
        self.assertAlmostEqual(found["SAPUTO"]["score"], 0.3)


class Build(unittest.TestCase):
    def test_resolves_listed_and_holds_unknown_including_legacy_cache(self):
        net = FakeNet({"Amplitude Energy Limited": lei("LEI1", "Amplitude Energy Limited", "AU", isins=["AU0000361909"]),
                       "Thule Marine AS": lei("LEI2", "Thule Marine AS", "NO", reg="912345678")})
        items = [item("DOF awarded contract by Amplitude Energy Limited"), item("DOF completes merger with Thule Marine AS")]
        doc = f.build(items, IDX, None, net, 90, 25, today=date(2026, 12, 13))
        res = {x["name"]: x["resolution"] for x in doc["items"]}
        self.assertEqual(res["Amplitude Energy Limited"]["status"], "listed")
        self.assertEqual(res["Amplitude Energy Limited"]["isin"], "AU0000361909")
        self.assertEqual(res["Thule Marine AS"]["status"], "needs_human")
        # Simulate an older cache that inferred unlisted from an empty mapping.
        doc["resolutions"]["THULE MARINE"]["status"] = "unlisted"
        self.assertEqual(res["Thule Marine AS"]["registrationNumber"], "912345678")
        self.assertTrue(res["Thule Marine AS"]["sourceUrl"].startswith("https://search.gleif.org/"))
        again = FakeNet({})
        doc2 = f.build(items, IDX, doc, again, 90, 25, today=date(2026, 12, 13))
        self.assertEqual(doc2["resolutions"]["THULE MARINE"]["status"], "needs_human")
        self.assertFalse(any(x["resolution"]["status"] == "unlisted" for x in doc2["items"]))
        self.assertEqual(again.calls, [])  # fresh answers come from the cache
        self.assertEqual(doc2["items"][0]["firstSeen"], doc["items"][0]["firstSeen"])

    def test_tracked_isin_drops_the_suggestion_and_lookups_are_capped(self):
        net = FakeNet({"Amplitude Energy Limited": lei("LEI1", "Amplitude Energy Limited", "AU", isins=["NO0000000001"])})
        items = [item("DOF awarded contract by Amplitude Energy Limited"), item("DOF signs with Nobody Else ASA")]
        doc = f.build(items, IDX, None, net, 90, 1, today=date(2026, 12, 13))
        self.assertEqual(doc["lookups"], 1)
        self.assertNotIn("Amplitude Energy Limited", [x["name"] for x in doc["items"]])
        self.assertEqual([x["resolution"]["status"] for x in doc["items"]], ["pending"])

    def test_unsure_gleif_match_needs_a_human(self):
        net = FakeNet({})
        doc = f.build([item("DOF signs with Aerovel Corporation")], IDX, None, net, 90, 25, today=date(2026, 12, 13))
        self.assertEqual(doc["items"][0]["resolution"]["status"], "needs_human")

    def test_offline_net_records_an_error_for_retry(self):
        doc = f.build([item("DOF signs with Aerovel Corporation")], IDX, None, f.Net(offline=True), 90, 25, today=date(2026, 12, 13))
        res = doc["items"][0]["resolution"]
        self.assertEqual(res["status"], "error")
        self.assertTrue(f.stale(res))


if __name__ == "__main__":
    unittest.main()


class Tagged(unittest.TestCase):
    def test_exchange_ticker_in_headline_blocks_unlisted(self):
        net = FakeNet({"Amarc Resources Ltd.": lei("LEI3", "Amarc Resources Ltd.", "CA", reg="137081527")})
        items = [item("Amarc Resources Ltd. (TSXV:AHR): DOF partnership", ticker="DOFG.OL", name="DOF")]
        doc = f.build(items, IDX, None, net, 90, 25, today=date(2026, 12, 13))
        self.assertEqual(doc["items"][0]["resolution"]["status"], "needs_human")


class Rotation(unittest.TestCase):
    def test_equal_evidence_candidates_rotate(self):
        from unittest.mock import patch
        def leads():
            return {f"LEAD {i:02}":dict(key=f"LEAD {i:02}",name=f"Lead {i:02}",score=1,articles={str(i)},coMentioned=set(),evidence=[],tagged=False) for i in range(50)}
        with patch.object(f,"mentions",side_effect=lambda *args:leads()):
            a=f.build([],IDX,None,None,90,0,today=date(2026,12,17))
            b=f.build([],IDX,a,None,90,0,today=date(2026,12,18))
        self.assertEqual(len(a["items"]),25)
        self.assertEqual(len(b["items"]),25)
        self.assertFalse({x["key"] for x in a["items"]}&{x["key"] for x in b["items"]})


class Expansion(unittest.TestCase):
    def test_exact_reference_only_and_no_tracked_or_ambiguous(self):
        row=dict(name="Example AB",figi="FIGI1",mic="XSTO",ticker="EX",securityType="Common Stock",shareClassFIGI="CLASS1")
        def leads(r, refs):
            return list(f.expansion_leads({"records":[r]},{"records":refs},IDX))
        self.assertEqual(len(leads(row,[row])),1)
        self.assertTrue(leads(row,[row])[0]["tagged"])
        self.assertFalse(leads(row,[]))
        self.assertFalse(leads(row,[row,row]))
        self.assertFalse(leads(row,[dict(row,ticker="OTHER")]))
        self.assertFalse(leads(dict(row,name="DOF"),[dict(row,name="DOF")]))


class MixedSources(unittest.TestCase):
    def test_direct_lead_precedes_reference_only_at_equal_age(self):
        from unittest.mock import patch
        row=dict(name="Aardvark AB",figi="FIGI1",mic="XSTO",ticker="AA",securityType="Common Stock",shareClassFIGI="CLASS1")
        lead=dict(key="ZEBRA",name="Zebra AB",tagged=False,url="https://example.test/disclosure",published="2026-12-17",headline="Contract")
        with patch.object(f,"counterparties",return_value=[lead]), patch.object(f,"resolve",return_value={"status":"needs_human"}) as resolve:
            result=f.build([],IDX,None,None,90,1,today=date(2026,12,18),instruments={"records":[row]})
        self.assertEqual(result["lookups"],1)
        self.assertEqual(resolve.call_args.args[1]["key"],"ZEBRA")
