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
    def test_joined_heading_is_not_an_issuer(self):
        self.assertIsNone(f.clean("ContractsAirbus SE"))
        self.assertEqual(f.clean("Airbus SE")[0], "Airbus SE")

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

class IntakeSafety(unittest.TestCase):
    def test_exact_listing_reference_suppresses_renamed_counterparty_only(self):
        data = {"entities": [{"id":"a","name":"DOF"}, {"id":"b","name":"Different Brand","listingId":"ref:XSTO:ATCO A"}],
                "relationships":[{"from":"a","to":"b","disclosedOn":"2026-12-10","subject":"deal",
                                  "sourceUrl":"https://example.test/record","evidenceStatus":"issuer_disclosed"}]}
        self.assertEqual(len(f.counterparties(data, IDX, "2026-11-01")), 1)
        self.assertEqual(f.counterparties(data, dict(IDX, listing_ids={"ref:XSTO:ATCO A"}), "2026-11-01"), [])

    def test_incomplete_identity_and_share_checks_never_mean_unlisted(self):
        with self.assertRaises(ValueError):
            f.complete_rows({"data": [], "meta":{"pagination":{"total":1}}}, 100)
        with self.assertRaises(ValueError):
            f.complete_rows({"data": [1], "links":{"next":"next-page"}}, 50)
        from unittest.mock import Mock
        for reply in [[], [{}], [{"warning":"No identifier found"}], [{"error":"limit"}]]:
            net = Mock()
            net.call.return_value = reply
            with self.assertRaises(ValueError):
                f.equity_isins(net, ["AU0000361909"])
        with self.assertRaises(ValueError):
            f.equity_isins(net, ["AU0000361909"]*31)

    def test_unmatched_security_is_a_review_item_not_an_outage_or_unlisted(self):
        class Missing(FakeNet):
            def call(self, url, body=None):
                if url == f.OPENFIGI:
                    return [{"warning":"No identifier found."}]
                return super().call(url, body)
        net = Missing({"Firm":lei("fixture", "Firm AS", "NO", "123456789", ["NO0000000000"])})
        result = f.resolve(net, {"key":"FIRM","name":"Firm AS"}, IDX)
        self.assertEqual((result["status"], result["lei"]), ("needs_human", "fixture"))
        self.assertTrue(result["ambiguousSecurities"])

    def test_issuer_hint_narrows_search_but_does_not_confirm_exchange(self):
        rec = lei("ID", "FEDERATED HERMES, INC.", "US", "123456", ["US0000000000"])
        entity = rec["record"]["attributes"]["entity"]
        entity["jurisdiction"] = "US-PA"
        net = FakeNet({"Federated Hermes":rec})
        lead = {"key":"FEDERATED HERMES","name":"Federated Hermes Inc",
                "evidence":[{"headline":"Federated Hermes Inc (NYSE:FHI) News"}]}
        result = f.resolve(net, lead, IDX)
        self.assertIn("US-PA", net.calls[0])
        self.assertEqual(result["status"], "listed")
        self.assertNotIn("verification", result)
        entity["jurisdiction"] = "US-NY"
        self.assertNotIn("lei", f.resolve(net, lead, IDX))

    def test_retry_older_misses_and_hold_future_or_malformed_cache(self):
        at = f.datetime.now(f.timezone.utc)
        for t in [(at - f.timedelta(days=4)).isoformat(), (at + f.timedelta(days=1)).isoformat(), None]:
            self.assertTrue(f.stale({"status":"needs_human","checkedAt":t}))

    def test_only_the_current_verifier_can_supply_a_receipt(self):
        from unittest.mock import patch, Mock
        import json
        for kind in ("listed", "unlisted", "needs_human"):
            row = {"key":"A", "resolution":{"status":"listed"}, "verification":{"matchHash":"stale"}}
            current = {"key":"A", "status":kind, "reason":"checked"}
            if kind != "needs_human":
                current["verification"] = {"matchHash":"current", "asOf":"2026-12-17T05:30:00Z"}
            answer = {"generation":47,"mode":"review","payloadHash":"hash","decisions":[current]}
            with patch("sync_onboarding_registry.fetch_registry", return_value={}), \
                 patch.object(f.subprocess, "run", return_value=Mock(returncode=0, stdout=json.dumps(answer))):
                result = f.review_queue({"items":[row]})
            self.assertEqual(result["registryPayloadHash"], "hash")
            self.assertEqual(row.get("verification"), current.get("verification"))
            self.assertEqual(row["resolution"]["status"], kind)
