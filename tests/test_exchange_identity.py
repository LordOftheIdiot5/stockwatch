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


def instrument_fixture(mic="XSTO", share="A"):
    """Synthetic instrument, lookup and cached listing. No provider access."""
    from registry_isin import FIRDS, OPENFIGI
    market, currency = {"XSTO": ("SS", "SEK"), "XCSE": ("DC", "DKK"), "XHEL": ("FH", "EUR")}[mic]
    isin, figi, lei = "SE0000122657", "BBG000000000", "549300W1OGQF5LZIH349"
    name = "FICTITIOUS" + ("-"+share if share else "")
    lid = f"registry:{mic}:{figi}"
    lead = dict(listingId=lid, mic=mic, figi=figi, isin=isin, currency=currency, lei=lei, shareClass=share)
    head = dict(schemaVersion=1, generated="2026-12-21T00:00:00Z")
    inv = dict(head, records=[dict(id=lid, name=name, mic=mic, figi=figi, identityStatus="figi_and_mic")])
    ref = dict(head, records=[dict(listingId=lid, registryMic=mic, figi=figi, registryName=name,
                                   checkedAt="2026-12-20", status="unresolved")])
    row = dict(mic=mic, isin=isin, lei=lei, gnr_cfi_code="ESVUFR", gnr_notional_curr_code=currency,
               gnr_full_name="Fictitious" + (" AB ser. "+share if share else ""),
               latest_received_flag="1", never_published_flag="0", status="UNCH",
               publication_date="2026-12-17T06:00:00Z", valid_from_date="2020-01-01T00:00:00Z")
    source = dict(url=FIRDS, checkedAt="2026-12-21", response=dict(numFound=1, start=0, docs=[row]))
    job = dict(idType="ID_ISIN", idValue=isin, micCode=mic, currency=currency, marketSecDes="Equity")
    hit = dict(name=name, ticker="TEST"+(share or ""), figi=figi, marketSector="Equity", exchCode=market)
    lookup = dict(url=OPENFIGI, checkedAt="2026-12-21", request=job, data=[hit])
    return lead, inv, ref, dict(firds=source, lookup=lookup)


class InstrumentReviewTests(unittest.TestCase):
    def check(self, fixture):
        from datetime import date
        from registry_isin import review_firds_evidence
        lead, inv, ref, proof = fixture
        return review_firds_evidence(lead, inv, ref, date(2026,12,21), proof)

    def test_exact_unresolved_and_known_registry_pair(self):
        for mic, share in (("XSTO","A"),("XSTO","B"),("XCSE",None),("XHEL",None)):
            sample = instrument_fixture(mic, share)
            lead, inv, ref, proof = sample
            self.assertEqual(self.check(sample), "identity_matched")
            self.assertNotIn("isin", ref["records"][0])
            inv["records"][0].update(isin=lead["isin"], identityStatus="isin_and_mic")
            ref["records"][0].update(isin=lead["isin"], currency=lead["currency"], status="verified", lei=lead["lei"])
            self.assertEqual(self.check(sample), "identity_matched")
            ref["records"][0]["lei"] = "549300EF0CDEQZBMA096"
            self.assertNotEqual(self.check(sample), "identity_matched")

    def test_hold_duplicate_filtered_or_conflicting_instruments(self):
        for change in ({}, {"latest_received_flag":"0"}, {"status":"CANC"}, {"mic":"XHEL","lei":"549300EF0CDEQZBMA096"}):
            sample = instrument_fixture()
            body = sample[3]["firds"]["response"]
            body["docs"].append(dict(body["docs"][0], **change))
            body["numFound"] += 1
            self.assertNotEqual(self.check(sample), "identity_matched")
        for change in (dict(start=1), dict(numFound=2), dict(numFound=True), dict(partialResults=True)):
            sample = instrument_fixture()
            sample[3]["firds"]["response"].update(change)
            self.assertNotEqual(self.check(sample), "identity_matched")

    def test_only_active_current_ordinary_shares_with_exact_class(self):
        for attr, bad in (("gnr_full_name", "Example AB ser. B"), ("gnr_full_name", "Example"),
                          ("gnr_notional_curr_code", "EUR"), ("mic", "FNSE"), ("isin", "SE0005497732"),
                          ("status", "CANC"), ("suspended", True), ("latest_received_flag", "0"),
                          ("never_published_flag", "1"), ("mrkt_trdng_trmination_date", "2026-12-01"),
                          ("gnr_cfi_code", "DBFTFR"), ("gnr_cfi_code", "EPXXXX"),
                          ("lei", "549300EF0CDEQZBMA096"), ("publication_date", None),
                          ("publication_date", "2026-12-22T00:00:00Z"), ("publication_date", "2026-12-06T00:00:00Z"),
                          ("valid_from_date", "2026-12-22T00:00:00Z"), ("valid_from_date", "2026-12-21")):
            sample = instrument_fixture()
            sample[3]["firds"]["response"]["docs"][0][attr] = bad
            self.assertNotEqual(self.check(sample), "identity_matched", attr)

    def test_hold_text_status_and_partial_solr_responses(self):
        for status in (" Withdrawn ", "EXPIRED", "terminated", "Reassigned", "blocked", "suspended"):
            for field in ("lookup", "listing", "lead"):
                sample = instrument_fixture()
                target = {"lookup":sample[3]["lookup"]["data"][0], "listing":sample[1]["records"][0],
                          "lead":sample[0]}[field]
                target["status"] = status
                self.assertEqual(self.check(sample), "evidence_withheld")
        for partial in (True, 1, "omitted", "false", None):
            sample = instrument_fixture()
            sample[3]["firds"]["responseHeader"] = {"status":0, "partialResults":partial}
            self.assertEqual(self.check(sample), "incomplete_reference")
        sample = instrument_fixture()
        sample[3]["firds"]["responseHeader"] = {"status":0, "partialResults":False}
        self.assertEqual(self.check(sample), "identity_matched")

    def test_pin_both_sources_mapping_and_issuer(self):
        for path, key, value in [(("lookup",), "warning","hold"), (("lookup",), "checkedAt","2026-12-20"),
                                 (("lookup","data",0), "exchCode","FH"), (("lookup","data",0),"ticker","TESTB"),
                                 (("lookup","data",0),"figi","BBG000000001"), (("lookup","request"),"currency","EUR"),
                                 (("firds",),"url","https://elsewhere.invalid"), (("firds",),"checkedAt","2026-12-22")]:
            sample = instrument_fixture()
            obj = sample[3]
            for part in path:
                obj = obj[part]
            obj[key] = value
            self.assertNotEqual(self.check(sample), "identity_matched", key)
        sample = instrument_fixture()
        sample[3]["lookup"]["data"] *= 2
        self.assertEqual(self.check(sample), "lookup_not_unique")
        sample = instrument_fixture()
        sample[0].pop("lei")
        self.assertEqual(self.check(sample), "invalid_lead")
        sample = instrument_fixture()
        sample[2]["records"][0].update(checkedAt="2026-11-30")
        self.assertEqual(self.check(sample), "stale_snapshot")


if __name__=="__main__":unittest.main()
