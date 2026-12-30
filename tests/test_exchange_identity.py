import io,zipfile,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import exchange_identity as m
class ExchangeIdentityTests(unittest.TestCase):
 def test_isin(self):
    self.assertTrue(m.valid_isin("NO0010096985"))
    self.assertTrue(m.valid_isin("US0378331005"))
    self.assertFalse(m.valid_isin("NO0010096986"))
 def test_archive_exact_venue(self):
    b=io.BytesIO()
    fields=["TradingDateTime","PublicationDateTime","MifidInstrumentID","MifidPrice","MifidQuantity","MifidCurrency","Venue","TradeUniqueIdentifier"]
    with zipfile.ZipFile(b,"w") as z:
        z.writestr("trades.csv","copyright\n"+";".join(fields)+"\n"+";;NO0010096985;10;1;NOK;XOSL;x\n;;NO0010096985;11;1;NOK;XOSL;y\n;;US0378331005;10;1;USD;XNAS;z\n")
    self.assertEqual(m.trade_keys(b.getvalue(),"XOSL"),[("NO0010096985","XOSL")])
 def test_unique_exact_match_and_conflict(self):
    rows=[{"id":"ref:XOSL:EQNR","mic":"XOSL","figi":"BBG000NSV6T3","isin":"NO0010096985"}]
    def fetch(j,k):
        self.assertEqual(j[0]["micCode"],"XOSL")
        return [{"data":[{"figi":"BBG000NSV6T3","marketSector":"Equity"}]}]
    good,c=m.reconcile([("NO0010096985","XOSL")],rows,"fixture",fetch)
    self.assertEqual(len(good),1);self.assertFalse(good[0]["pricePublicationAllowed"])
    bad,c=m.reconcile([("US0378331005","XOSL")],rows,"fixture",fetch)
    self.assertEqual(bad,[]);self.assertEqual(c["conflicting_identity"],1)
    bad,c=m.reconcile([("NO0010096985","XOSL")],rows+[dict(rows[0],id="duplicate")],"fixture",fetch)
    self.assertEqual(bad,[]);self.assertEqual(c["ambiguous_listing"],1)
 def test_ambiguous_figi(self):
    def fetch(j,k):
        return [{"data":[{"figi":"BBG000NSV6T3","marketSector":"Equity"},{"figi":"BBG000NSV6T4","marketSector":"Equity"}]}]
    a,c=m.reconcile([("NO0010096985","XOSL")],[],"fixture",fetch)
    self.assertEqual(a,[]);self.assertEqual(c["ambiguous_figi"],1)
 def test_universe(self):
    rows=m.universe()
    # 500 curated listings plus whatever the onboarding admin added (rows marked "onboarding").
    import json,pathlib
    added=sum(1 for t in json.loads((pathlib.Path(__file__).resolve().parents[1]/"watchlist.json").read_text(encoding="utf-8"))["tickers"] if t.get("onboarding"))
    self.assertEqual(len(rows),500+added)
    hydro=[r for r in rows if r.get("isin")=="NO0005052605" and r.get("mic")=="XOSL"]
    self.assertEqual(len(hydro),1)
    self.assertEqual(hydro[0]["id"],"NHY.OL")
    self.assertEqual(len({r["id"] for r in rows}),500+added)


class PrivateIdentityReviewTests(unittest.TestCase):
    def setUp(self):
        self.lead = dict(listingId="registry:XSTO:BBG000BC0YZ7", mic="XSTO", figi="BBG000BC0YZ7",
                         isin="SE0016589170", currency="SEK", shareClass="A")
        self.listing = dict(id=self.lead["listingId"], mic="XSTO", figi=self.lead["figi"],
                            isin=self.lead["isin"], name="Example-A", identityStatus="isin_and_mic")
        self.reference = dict(listingId=self.lead["listingId"], registryMic="XSTO", figi=self.lead["figi"],
                              isin=self.lead["isin"], currency="SEK", registryName="Example-A",
                              status="verified", checkedAt="2026-12-20")
        self.inventory = dict(schemaVersion=1, generated="2026-12-21T03:00:00Z", records=[self.listing])
        self.registry = dict(schemaVersion=1, generated="2026-12-21T01:00:00Z", records=[self.reference])

    def review(self, **change):
        from datetime import date
        from registry_isin import review_registry_lead
        return review_registry_lead(self.lead | change, self.inventory, self.registry, date(2026, 12, 21))

    def proof(self):
        notice = dict(url="https://view.news.eu.nasdaq.com/view?id=abc123&lang=en",
                      published="2026-12-09", checkedAt="2026-12-21", isin=self.lead["isin"],
                      mic="XSTO", ticker="TEST A", shareClass="A")
        job = dict(idType="ID_ISIN", idValue=self.lead["isin"], currency="SEK", micCode="XSTO", marketSecDes="Equity")
        reply = dict(ticker="TESTA", figi=self.lead["figi"], marketSector="Equity", exchCode="SS", name="Example-A")
        lookup = dict(url="https://api.openfigi.com/v3/mapping", checkedAt="2026-12-21", request=job, data=[reply])
        return dict(notice=notice, lookup=lookup)

    def dated(self, proof):
        from datetime import date
        from registry_isin import review_dated_evidence
        return review_dated_evidence(self.lead, self.inventory, self.registry, date(2026, 12, 21), proof)

    def test_private_join_can_explain_but_never_write_an_unresolved_listing(self):
        self.reference.update(status="unresolved", currency=None, isin=None)
        self.listing.update(identityStatus="figi_and_mic", isin=None)
        self.assertEqual(self.dated(self.proof()), "identity_matched")
        self.assertIsNone(self.reference["isin"])
        self.assertIsNone(self.listing["isin"])
        self.reference["status"] = "withdrawn"
        self.assertEqual(self.dated(self.proof()), "registry_conflict")

    def test_old_notice_does_not_become_current_when_read_again(self):
        proof = self.proof()
        proof["notice"]["published"] = "2026-12-06"
        self.assertEqual(self.dated(proof), "historical_notice")
        proof["notice"]["published"] = "2026-12-07"
        self.assertEqual(self.dated(proof), "identity_matched")
        for part, key in (("notice", "published"), ("notice", "checkedAt"), ("lookup", "checkedAt")):
            for stamp in ("2026-12-22", None, "2026-12-01", "2026-11-31"):
                proof = self.proof()
                proof[part][key] = stamp
                self.assertNotEqual(self.dated(proof), "identity_matched")

    def test_lookup_rejects_non_unique_replies_and_non_exchange_sources(self):
        for hits in ([], [None], self.proof()["lookup"]["data"] * 2):
            proof = self.proof()
            proof["lookup"]["data"] = hits
            self.assertEqual(self.dated(proof), "lookup_not_unique")
        for part in ("notice", "lookup"):
            proof = self.proof()
            proof[part]["url"] = "https://www.nasdaq.com.example/press-release/other"
            self.assertEqual(self.dated(proof), "source_mismatch")

    def test_reject_ambiguous_locator_stale_mapping_and_withdrawn_claim(self):
        for extra in ("&id=abc123", "&iD=other", "&ID=XYZ", "&redirect=other"):
            proof = self.proof()
            proof["notice"]["url"] += extra
            self.assertEqual(self.dated(proof), "source_mismatch")
        for key in ("revoked", "expired", "reviewRequired"):
            proof = self.proof()
            proof["notice"][key] = True
            self.assertEqual(self.dated(proof), "evidence_withheld")
        self.reference["checkedAt"] = "2026-12-01"
        self.assertEqual(self.dated(self.proof()), "stale_snapshot")

    def test_query_and_reply_must_belong_to_the_exact_share_class(self):
        for name, changes in (
                ("notice", dict(shareClass="B", ticker="TEST B", mic="FNSE", isin="SE0005497732", currency="EUR")),
                ("request", dict(idValue="SE0005497732", micCode="FNSE", currency="EUR", marketSecDes="Fund")),
                ("hit", dict(ticker="TESTB", figi="BBG000BC1188", name="Example-B", marketSector="Fund",
                             shareClass="B", exchCode="FH", currency="DKK"))):
            for key, value in changes.items():
                proof = self.proof()
                row = {"notice": proof["notice"], "request": proof["lookup"]["request"],
                       "hit": proof["lookup"]["data"][0]}[name]
                row[key] = value
                with self.subTest(name=name, key=key):
                    self.assertNotEqual(self.dated(proof), "identity_matched")

    def test_exact_class_is_distinct_from_a_sibling_or_an_unverified_claim(self):
        self.assertEqual(self.review(), "identity_matched")
        self.assertEqual(self.review(shareClass="B"), "class_conflict")
        self.assertEqual(self.review(shareClass=None), "class_conflict")
        self.reference["registryName"] = "Example-B"
        self.assertEqual(self.review(), "class_conflict")
        self.reference["registryName"] = self.listing["name"] = "Example"
        self.assertEqual(self.review(), "class_unverified")
        self.reference.update(status="unresolved", isin=None)
        self.assertEqual(self.review(shareClass=None), "unverified_mapping")

    def test_even_an_exact_isin_needs_its_own_mic_figi_and_currency(self):
        for patch in (dict(registryMic="FNSE"), dict(figi="BBG000BC1188"), dict(currency="EUR"),
                      dict(isin="SE0005497732")):
            with self.subTest(patch=patch):
                self.registry["records"] = [self.reference | patch]
                self.assertEqual(self.review(), "identity_conflict")
        self.assertEqual(self.review(mic="FNSE"), "invalid_lead")
        self.assertEqual(self.review(isin="SE0016589171"), "invalid_lead")

    def test_duplicate_or_reused_keys_are_never_resolved_by_input_order(self):
        for patch in ({}, dict(listingId="other", figi="BBG000BC1188"), dict(listingId="other", isin=None)):
            self.registry["records"] = [self.reference | patch, self.reference]
            self.assertEqual(self.review(), "ambiguous_listing")
        self.registry["records"] = []
        self.assertEqual(self.review(), "missing_listing")
        self.registry.update(verified=1, unresolved=0)
        self.assertEqual(self.review(), "incomplete_registry")

    def test_require_dated_evidence_no_later_than_both_snapshots(self):
        for stamp in ("2026-12-22", None, "2026-02-29"):
            self.reference["checkedAt"] = stamp
            self.assertEqual(self.review(), "undated_mapping")
        for generated in ("2026-12-22T01:00:00Z", None, "2026-12-20"):
            self.registry["generated"] = generated
            self.assertEqual(self.review(), "missing_snapshot")


if __name__=="__main__":unittest.main()
