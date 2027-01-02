"""Offline contract tests for official no-key providers (no network needed)."""
from __future__ import annotations
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
import open_data as o


class OpenDataTests(unittest.TestCase):
    def test_csv_parses_dated_numeric_observations_only(self):
        sample = (b"\xef\xbb\xbfFREQ,TIME_PERIOD,OBS_VALUE\n"
                  b"B,2026-11-10,9.1234\nB,2026-11-11,9.55\n"
                  b"B,2026-11-12,not-a-number\nB,bad,100\n")
        self.assertEqual(o.parse_csv_series(sample), [
            {"date":"2026-11-10","value":9.1234},
            {"date":"2026-11-11","value":9.55}])
        semicolon = b"TIME_PERIOD;OBS_VALUE\n2026-11-10;10.1\n"
        self.assertEqual(o.parse_csv_series(semicolon)[0]["value"], 10.1)

    def test_world_bank_keeps_real_annual_values_per_country(self):
        data = [{"page":1}, [
            {"country":{"id":"NO"},"date":"2025","value":2.4},
            {"country":{"id":"NO"},"date":"2024","value":1.2},
            {"country":{"id":"SE"},"date":"2025","value":None},
            {"country":{"id":"US"},"date":"2025","value":3.1},
            {"country":{"id":"ZZ"},"date":"2025","value":999}
        ]]
        x=o.parse_world_bank(data, "NY.GDP.MKTP.KD.ZG")
        self.assertEqual([r["value"] for r in x["NO"]],[1.2,2.4])
        self.assertNotIn("SE",x)
        self.assertNotIn("ZZ",x)

    def test_eurostat_dimension_index_and_2026_schema(self):
        data = {"id":["freq","unit","coicop18","geo","time"],
                "size":[1,1,1,1,2],
                "dimension":{
                    "freq":{"category":{"index":{"M":0}}},
                    "unit":{"category":{"index":{"RCH_A":0}}},
                    "coicop18":{"category":{"index":{"TOTAL":0}}},
                    "geo":{"category":{"index":{"NO":0}}},
                    "time":{"category":{"index":{"2026-08":0,"2026-09":1}}}
                },"value":{"0":2.1,"1":2.5}}
        values=o.parse_eurostat(data)
        self.assertEqual([v["value"] for v in values],[2.1,2.5])
        self.assertEqual(values[-1]["date"],"2026-09-01")
        self.assertEqual(o.parse_eurostat(data,"SE"),[])

    def test_issuer_name_matches_are_conservative(self):
        records=[{"navn":"Example Marine ASA","organisasjonsnummer":"123456789"}]
        self.assertEqual(o.exact_candidate("Example Marine",records,lambda r:r["navn"]), records[0])
        self.assertIsNone(o.exact_candidate("Example",records,lambda r:r["navn"]))
        self.assertIsNone(o.exact_candidate("Example Marine",records*2,lambda r:r["navn"]))

    def test_identity_check_rotates_without_verifying_ticker(self):
        watch={"tickers":[{"ticker":"ABC.OL","name":"Example ASA"},
                          {"ticker":"XYZ.ST","name":"Example Sweden"}]}
        prev={"identityCandidates":[]}
        with mock.patch.object(o,"gleif_candidate",return_value=None) as g, \
             mock.patch.object(o,"brreg_candidate",return_value=None) as b, \
             mock.patch.object(o.time,"sleep",return_value=None):
            candidate, lookups, attempted, errors = o.identity_candidates(prev, watch, limit=3)
            self.assertEqual(candidate,[])
            self.assertEqual(attempted,{"gleif":2,"brreg":1})
            self.assertEqual(len(lookups),3)
            self.assertTrue(all(x["result"]=="no_unique_match" for x in lookups))
            old={"identityCandidates":[],"identityLookups":lookups}
            _,_,later,_=o.identity_candidates(old,watch,limit=3)
            self.assertEqual(later,{"gleif":0,"brreg":0})
            self.assertEqual(g.call_count,2)
            self.assertEqual(b.call_count,1)

    def test_failed_source_keeps_old_values_and_reports_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"data").mkdir()
            old={"series":[{"key":"fx:USD/NOK","provider":"norges_bank","value":9.23,
                            "period":"2026-11-11","observedAt":"2026-11-11T16:00:00Z"}]}
            (root/"data/open-data.json").write_text(json.dumps(old),encoding="utf8")
            with mock.patch.object(o,"fx_norges",side_effect=ConnectionError("network down")), \
                 mock.patch.object(o,"fx_ecb",return_value=None), \
                 mock.patch.object(o,"cpi_ssb",return_value=[]), \
                 mock.patch.object(o,"world_bank",return_value=[]), \
                 mock.patch.object(o,"eurostat",return_value=[]), \
                 mock.patch.object(o,"public_shorts",return_value={"trackedInRegister":0,"matchedByVerifiedIsin":[]}), \
                 mock.patch.object(o,"utcnow",return_value="2026-11-13T00:00:00Z"):
                result=o.build(root,mode="daily",now=datetime(2026,11,13,tzinfo=timezone.utc))
            self.assertEqual(result["series"][0]["value"],9.23)
            self.assertEqual(result["series"][0]["observedAt"],"2026-11-11T16:00:00Z")
            status={s["id"]:s for s in result["sources"]}
            self.assertEqual(status["norges_bank"]["status"],"error")
            self.assertEqual(status["gleif"]["status"],"not_checked")
            self.assertEqual(json.loads((root/"data/open-data.json").read_text())["mode"],"daily")

    def test_temporary_502_is_retried_but_403_is_not(self):
        import urllib.error
        from unittest import mock
        class FakeResponse:
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self,n): return b'ok'
        retryable=urllib.error.HTTPError("https://example.org",502,"Bad Gateway",None,None)
        forbidden=urllib.error.HTTPError("https://example.org",403,"Forbidden",None,None)
        with mock.patch.object(o.urllib.request,"urlopen",side_effect=[retryable,FakeResponse()]) as op, \
             mock.patch.object(o.time,"sleep") as sleep:
            self.assertEqual(o.get_bytes("https://example.org"),b'ok')
            self.assertEqual(op.call_count,2)
            sleep.assert_called_once()
        with mock.patch.object(o.urllib.request,"urlopen",side_effect=forbidden) as op:
            with self.assertRaises(urllib.error.HTTPError):
                o.get_bytes("https://example.org")
            self.assertEqual(op.call_count,1)

    def test_network_client_has_descriptive_user_agent_and_size_cap(self):
        class FakeResponse:
            def __init__(self,p): self.p=p
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self,n): return self.p[:n]
        with mock.patch.object(o.urllib.request,"urlopen",return_value=FakeResponse(b'{}')) as opener:
            self.assertEqual(o.fetch_json("https://example.org/api"),{})
            self.assertIn("StockwatchResearch",opener.call_args.args[0].get_header("User-agent"))
        with mock.patch.object(o.urllib.request,"urlopen",return_value=FakeResponse(b"abcdef")):
            with self.assertRaises(ValueError): o.get_bytes("https://example.org/api",max_bytes=3)


class NorwegianMacroTests(unittest.TestCase):
    CSV=("FREQ,BASE_CUR,QUOTE_CUR,TENOR,DECIMALS,CALCULATED,UNIT_MULT,COLLECTION,TIME_PERIOD,OBS_VALUE\n"
         "B,CHF,NOK,SP,2,false,2,C,2026-12-10,\"1,150.00\"\n"
         "B,CHF,NOK,SP,2,false,2,C,2026-12-11,\"1,153.71\"\n").encode()
    def test_norges_bank_per_100_quotes_become_per_unit(self):
        rows=o.parse_csv_series(self.CSV)
        self.assertEqual(rows,[{"date":"2026-12-10","value":11.5},{"date":"2026-12-11","value":11.5371}])
        sek=b"FREQ,BASE_CUR,UNIT_MULT,TIME_PERIOD,OBS_VALUE\nB,SEK,2,2026-12-11,95.1\nB,SEK,x,2026-12-12,95.2\n"
        self.assertEqual(o.parse_csv_series(sek),[{"date":"2026-12-11","value":0.951}])
    def test_policy_rate_keeps_zero_only_when_allowed(self):
        raw=b"FREQ,INSTRUMENT_TYPE,TIME_PERIOD,OBS_VALUE\nB,KPRA,2021-01-04,0\nB,KPRA,2026-12-10,4.5\n"
        self.assertEqual(len(o.parse_csv_series(raw)),1)
        self.assertEqual(o.parse_csv_series(raw,allow_zero=True)[0],{"date":"2021-01-04","value":0.0})
        with mock.patch.object(o,"get_bytes",return_value=raw) as g:
            item=o.policy_rate_norges()
        self.assertEqual((item["key"],item["value"],item["unit"],item["license"]),("policy_rate:NO",4.5,"percent","NLOD 2.0"))
        self.assertIn("/IR/B.KPRA.SD.R?",g.call_args.args[0])
    def ssb(self,**change):
        payload={"class":"dataset","id":["VareTjenesteGrp","ContentsCode","Tid"],"size":[1,2,3],
                 "dimension":{"VareTjenesteGrp":{"category":{"index":{"00":0}}},
                              "ContentsCode":{"category":{"index":{"KpiIndMnd":0,"Tolvmanedersendring":1}}},
                              "Tid":{"category":{"index":{"2026M09":0,"2026M10":1,"2026M11":2}}}},
                 "value":[104,104.3,None,3.4,3.6,3.3]}
        payload.update(change)
        return payload
    def test_ssb_cpi_decodes_by_index_and_skips_missing(self):
        rows=o.parse_ssb_cpi(self.ssb())
        self.assertEqual(rows["KpiIndMnd"],[{"date":"2026-09-01","value":104.0},{"date":"2026-10-01","value":104.3}])
        self.assertEqual(rows["Tolvmanedersendring"][-1],{"date":"2026-11-01","value":3.3})
        with mock.patch.object(o,"fetch_json",return_value=self.ssb()):
            items=o.cpi_ssb()
        self.assertEqual([(x["key"],x["unit"],x["license"],x["frequency"]) for x in items],
            [("cpi:NO","index 2025=100","CC BY 4.0","monthly"),("cpi_yoy:NO","percent","CC BY 4.0","monthly")])
    def test_ssb_cpi_rejects_wrong_shape_or_content(self):
        bad=[self.ssb(id=["ContentsCode","VareTjenesteGrp","Tid"]),self.ssb(value=[1,2,3]),
             self.ssb(dimension={**self.ssb()["dimension"],"VareTjenesteGrp":{"category":{"index":{"01":0}}}}),
             self.ssb(dimension={**self.ssb()["dimension"],"ContentsCode":{"category":{"index":{"KpiIndMnd":0,"KpiVektMnd":1}}}}),
             {"class":"error"}]
        for payload in bad:
            with self.assertRaises(ValueError):o.parse_ssb_cpi(payload)

class PrivateRegistryChecks(unittest.TestCase):
    def setUp(self):
        number = "999999999"
        self.row = dict(organisasjonsnummer=number, navn="EXAMPLE HOLDING AS",
                        organisasjonsform={"kode":"AS"}, konkurs=False, underAvvikling=False,
                        underTvangsavviklingEllerTvangsopplosning=False, unrelated="DO_NOT_KEEP")
        url = "https://data.brreg.no/enhetsregisteret/api/enheter/"+number
        self.args = dict(
            binding=dict(groupId="INV031", purpose="reporting_entity", identityReviewed=True,
                         orgNumber=number, legalName=self.row["navn"], form="AS"),
            grant=dict(reviewed=True, privateReview=True, retention=True, paused=False, source=url,
                       validFrom="2026-01-01T00:00:00Z", validUntil="2027-01-01T00:00:00Z"),
            source=url, observed_at="2026-12-15T11:00:00Z", as_of="2026-12-15T14:00:00Z")

    def check(self, row=None, **changes):
        out = o.review_norwegian_entity(self.row if row is None else row, **{**self.args, **changes})
        self.assertFalse(out["ownershipVerified"] or out["alerts"] or out["publicationAllowed"] or out["collectionAllowed"])
        self.assertNotIn("DO_NOT_KEEP", str(out))
        return out["status"]

    def test_exact_legal_record_only(self):
        self.assertEqual(self.check(),"matched")
        for patch in (dict(navn="EXAMPLE AS"), dict(navn="Example Holding AS"),
                      dict(organisasjonsnummer="000000000"),dict(overordnetEnhet="999999999"),
                      dict(organisasjonsform={"kode":"BEDR"}),dict(konkurs=True),
                      dict(underAvvikling=None),dict(slettedato="2026-12-01")):
            self.assertEqual(self.check(dict(self.row, **patch)), "held")

    def test_scope_and_source(self):
        for patch in (dict(orgNumber="000000000"),dict(orgNumber="123456789"),dict(form="ASA"),
                      dict(groupId="INV000"),dict(purpose="owner"),dict(identityReviewed=1)):
            self.assertEqual(self.check(binding=dict(self.args["binding"],**patch)), "held")
        self.assertEqual(self.check(source=self.args["source"].replace("/enheter/", "/underenheter/")), "held")
        for patch in (dict(retention=False),dict(paused=True),dict(validUntil=self.args["as_of"])):
            self.assertEqual(self.check(grant=dict(self.args["grant"],**patch)),"held")

    def test_timestamp_boundary(self):
        for t in ("2026-12-14T14:00:00Z","2026-12-15T15:00:00Z","2026-12-15"):
            self.assertEqual(self.check(observed_at=t),"held")


if __name__=="__main__":
    unittest.main()
