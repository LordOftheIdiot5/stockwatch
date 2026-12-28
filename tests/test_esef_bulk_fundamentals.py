import sys
import unittest
from unittest.mock import patch, call, MagicMock
from datetime import date
from urllib.error import HTTPError, URLError
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import esef_bulk_fundamentals as m

LEI="549300EF0CDEQZBMA096"
END="2025-12-31"
F={"lei":LEI,"periodEnd":END,"published":"2026-03-02","availableDate":"2026-03-02",
   "sourceUrl":"https://filings.xbrl.org/filing/example","jsonUrl":"https://filings.xbrl.org/example.json"}
N={"ifrs":"https://xbrl.ifrs.org/taxonomy/2025-03-27/ifrs-full","lei":"http://standards.iso.org/iso/17442","iso4217":"http://www.xbrl.org/2003/iso4217"}
def fact(c,v,p="2025-01-01T00:00:00/2026-01-01T00:00:00",**dims):
    return {"value":str(v),"dimensions":{"concept":"ifrs:"+c,"entity":"lei:"+LEI,"unit":"iso4217:EUR","period":p,**dims}}
def report():
    return {"documentInfo":{"namespaces":N},"facts":{
        "a":fact("Assets",100,"2026-01-01T00:00:00"),
        "b":fact("Equity",50,"2026-01-01T00:00:00"),
        "c":fact("ProfitLoss",10),
        "d":fact("Revenue",80),
        "e":fact("Revenue",500,segment="ext:Other"),
        "f":fact("Revenue",1,"2024-01-01T00:00:00/2025-01-01T00:00:00")}}
class IndexRecoveryTests(unittest.TestCase):
    today = date(2026, 12, 1)

    def response(self, year, raw=b'{"included":[],"data":[]}'):
        r = MagicMock()
        r.__enter__.return_value = r
        r.geturl.return_value = m.BASE + f"indexes/filings-{year}.json"
        r.read.return_value = raw
        return r

    def test_both_indexes_recover_without_repeating_the_daily_claim_or_publication(self):
        import io
        from contextlib import redirect_stdout
        prior = {"profiles":[{"issuerLei":LEI, "listingIds":["a"]}]}
        trace = io.StringIO()
        with patch.object(m, "urlopen", side_effect=[
                URLError(TimeoutError("do not log")), self.response(2025),
                ConnectionResetError(), ConnectionAbortedError(), self.response(2026)]) as get, \
                patch.object(m.time, "sleep") as sleep, patch.object(m, "claim_day", return_value=True) as claim, \
                patch.object(m, "reference_issuers", return_value={LEI:["a"]}) as refs, \
                patch.object(m, "archive", return_value="fixture") as archive, \
                patch.object(m, "save_pointer") as pointer, redirect_stdout(trace):
            m.acquire("mock", prior, self.today, 25)
        claim.assert_called_once_with("mock", self.today)
        refs.assert_called_once_with("mock")
        archive.assert_called_once()
        pointer.assert_called_once_with("mock", "fixture")
        self.assertEqual(archive.call_args.args[1]["newOrUpdatedIssuers"], 0)
        self.assertEqual([x.args[0].full_url[-9:] for x in get.call_args_list],
                         ["2025.json"] * 2 + ["2026.json"] * 3)
        self.assertEqual(sleep.call_args_list, [call(1),call(1),call(2)])
        self.assertNotIn("do not log",trace.getvalue())
        self.assertIn("ESEF_INDEX",trace.getvalue())

    def test_exhausted_second_index_never_advances_an_old_pointer(self):
        from http.client import IncompleteRead
        prior = {"profiles":[{"issuerLei":LEI, "listingIds":["a"]}], "acceptedIssuers":1}
        with patch.object(m,"urlopen",side_effect=[self.response(2025)] + [IncompleteRead(b"")] * 3) as get, \
                patch.object(m.time,"sleep") as sleep, patch.object(m,"claim_day",return_value=True) as claim, \
                patch.object(m,"reference_issuers",return_value={LEI:["a"]}), \
                patch.object(m,"archive") as archive, patch.object(m,"save_pointer") as pointer, \
                patch("builtins.print") as output:
            with self.assertRaises(IncompleteRead):
                m.acquire("mock",prior,self.today,25)
        self.assertEqual(get.call_count,4)
        self.assertEqual(sleep.call_args_list,[call(1),call(2)])
        claim.assert_called_once()
        archive.assert_not_called()
        pointer.assert_not_called()
        self.assertNotIn("ESEF_BULK ",str(output.call_args_list))
        self.assertIn("exhausted",str(output.call_args_list))

    def test_no_retry_for_certificate_access_denial_http_or_invalid_input(self):
        import ssl, socket
        cases = [(URLError(ssl.SSLCertVerificationError()), URLError),
                 (URLError(socket.gaierror(socket.EAI_NONAME, "permanent")), URLError),
                 (URLError("unknown"), URLError), (self.response(2024), ValueError),
                 (self.response(2025,b"malformed"),ValueError)]
        for code in (401,403,429,503):
            cases.append((HTTPError("hidden",code,"stop",{"Retry-After":"900"},None),HTTPError))
        for failure, expected in cases:
            with self.subTest(failure=type(failure)), patch.object(m,"urlopen",side_effect=[failure]) as get, \
                    patch.object(m.time,"sleep") as sleep, patch("builtins.print") as output:
                with self.assertRaises(expected):
                    m.collect({},self.today)
            get.assert_called_once()
            sleep.assert_not_called()
            self.assertNotIn("hidden",str(output.call_args_list))

    def test_expired_budget_never_starts_another_attempt(self):
        with patch.object(m.time, "monotonic", side_effect=[0, 0, 179]), \
                patch.object(m, "urlopen", side_effect=TimeoutError()) as get, \
                patch.object(m.time, "sleep") as sleep, patch("builtins.print"):
            with self.assertRaises(TimeoutError):
                m.collect({},self.today)
        get.assert_called_once()
        sleep.assert_not_called()

    def test_oversized_input_is_not_retried(self):
        with patch.object(m, "LIMIT", 4), patch.object(m, "urlopen", return_value=self.response(2025)) as get, \
                patch.object(m.time, "sleep") as sleep, patch("builtins.print"):
            with self.assertRaisesRegex(ValueError, "source size"):
                m.collect({},self.today)
        get.assert_called_once()
        sleep.assert_not_called()

    def test_inactive_or_already_claimed_never_reenters_index(self):
        prior = {"asOf":"2026-11-30","acceptedIssuers":1}
        for change in ({"runStatus":"access_denied"},{"retryNotBefore":"2026-12-02"},
                       {"asOf":"2026-12-01"},{}):
            with self.subTest(change=change), patch.object(m,"claim_day",return_value=False) as claim, \
                    patch.object(m,"urlopen") as get, patch.object(m,"archive") as archive, \
                    patch.object(m,"save_pointer") as pointer, patch("builtins.print") as output:
                m.acquire("mock",dict(prior,**change),self.today,25)
            self.assertEqual(claim.call_count,0 if change else 1)
            get.assert_not_called()
            archive.assert_not_called()
            pointer.assert_not_called()
            self.assertIn("ESEF_HOLD",str(output.call_args_list))

    def test_not_found_is_skipped_without_retry(self):
        with patch.object(m,"urlopen",side_effect=[
                HTTPError("",404,"no such index",{},None),self.response(2026)]) as get, \
                patch.object(m.time,"sleep") as sleep, patch("builtins.print") as output:
            self.assertEqual(m.collect({},self.today)["attemptedIssuers"],0)
        self.assertIn("status=skipped reason=http_404",str(output.call_args_list))
        self.assertEqual(get.call_count,2)
        sleep.assert_not_called()

    def test_shared_time_budget_limits_socket_timeout_and_rejects_late_response(self):
        with patch.object(m.time,"monotonic",side_effect=[0,0,20,179,181]), \
                patch.object(m,"urlopen",side_effect=[self.response(2025),self.response(2026)]) as get, \
                patch.object(m.time,"sleep") as sleep, patch("builtins.print"):
            with self.assertRaises(TimeoutError):
                m.collect({},self.today)
        self.assertEqual([x.kwargs["timeout"] for x in get.call_args_list],[45,1])
        sleep.assert_not_called()


class ESEFTests(unittest.TestCase):
    def test_extract_period_and_dimensions(self):
        r=m.extract(report(),F)
        self.assertEqual(r["metrics"],{"assets":"100","equity":"50","netIncome":"10","revenue":"80"})
        self.assertEqual(r["periodStart"],"2025-01-01")
    def test_conflicts_and_wrong_lei(self):
        d=report();d["facts"]["g"]=fact("Revenue",99)
        r=m.extract(d,F)
        self.assertNotIn("revenue",r["metrics"])
        self.assertEqual(r["conflictingFacts"],1)
        d["facts"]["h"]=fact("Assets",99,"2026-01-01T00:00:00")
        with self.assertRaises(ValueError):m.extract(d,F)
        with self.assertRaises(ValueError):m.extract(report(),F|{"lei":"OTHER"})
    def test_currency_and_period(self):
        d=report();d["facts"]["g"]=fact("Assets",90,"2026-01-01T00:00:00",unit="iso4217:USD")
        with self.assertRaises(ValueError):m.extract(d,F)
        self.assertFalse(m.period_matches("2025-12-31T00:00:00",date(2025,12,31),"instant"))
        self.assertFalse(m.period_matches("2025-10-01T00:00:00/2026-01-01T00:00:00",date(2025,12,31),"duration"))
    def test_version_disagreement(self):
        a=m.extract(report(),F);b={**a,"metrics":{**a["metrics"],"revenue":"99"}}
        r=m.combine([a,b],[F,F],["listing"])
        self.assertNotIn("revenue",r["metrics"])
        self.assertEqual(r["valuationStatus"],"review_and_price_required")
        b["metrics"]["assets"]="99"
        with self.assertRaises(ValueError):m.combine([a,b],[F,F],["listing"])
    def test_index_exact_identity_and_available_date(self):
        a={"fxo_id":LEI+"-2025-12-31-ESEF-FI-0","period_end":END,"published":None,
           "date_added":"2026-03-02T00:00:00","json_url":"/example.json","error_count":0}
        f={"type":"filing","attributes":a,"relationships":{"entity":{"data":{"id":"1"}}}}
        doc={"included":[{"type":"entity","id":"1","attributes":{"identifier":LEI}}],"data":[f]}
        g=m.index_filings(doc,{LEI:["listing"]},date(2026,12,1))
        self.assertIsNone(g[LEI][0]["published"])
        self.assertEqual(g[LEI][0]["availableDate"],"2026-03-02")
        a["json_url"]="https://example.com/other.json"
        self.assertEqual(dict(m.index_filings(doc,{LEI:["listing"]},date(2026,12,1))),{})
    def test_collect_deduplicates_issuer_listings(self):
        a={"fxo_id":LEI+"-2025-12-31-ESEF-FI-0","period_end":END,"published":"2026-03-02",
           "json_url":"/example.json","error_count":0}
        doc={"included":[{"type":"entity","id":"1","attributes":{"identifier":LEI}}],
             "data":[{"type":"filing","attributes":a,"relationships":{"entity":{"data":{"id":"1"}}}}]}
        def fetcher(url,limit):return doc if "/indexes/" in url else report()
        r=m.collect({LEI:["a","b"]},date(2026,12,1),fetcher=fetcher)
        self.assertEqual((r["acceptedIssuers"],r["acceptedListings"]),(1,2))
        self.assertEqual(r["publication"],"private_review_only")

    def test_resume_and_cooldown(self):
        prior={"profiles":[],"acceptedIssuers":0,"retryNotBefore":"2026-12-02"}
        def fail(*args):raise AssertionError("no fetch during cooldown")
        r=m.collect({},date(2026,12,1),fetcher=fail,prior=prior)
        self.assertEqual(r["runStatus"],"rate_limit_cooldown")
        self.assertEqual(r["attemptedIssuers"],0)
        r=m.collect({},date(2026,12,3),fetcher=fail,prior={"runStatus":"access_denied"})
        self.assertEqual(r["runStatus"],"access_denied")
    def test_prior_profile_is_not_downloaded_again(self):
        a={"fxo_id":LEI+"-2025-12-31-ESEF-FI-0","period_end":END,"published":"2026-03-02",
           "json_url":"/example.json","error_count":0}
        doc={"included":[{"type":"entity","id":"1","attributes":{"identifier":LEI}}],
             "data":[{"type":"filing","attributes":a,"relationships":{"entity":{"data":{"id":"1"}}}}]}
        def first(url,limit):return doc if "/indexes/" in url else report()
        prior=m.collect({LEI:["a"]},date(2026,12,1),fetcher=first)
        def second(url,limit):
            if "/indexes/" not in url:raise AssertionError("duplicate report retrieval")
            return doc
        r=m.collect({LEI:["a","b"]},date(2026,12,2),fetcher=second,prior=prior)
        self.assertEqual(r["acceptedIssuers"],1)
        self.assertEqual(r["acceptedListings"],2)
        self.assertEqual(r["newOrUpdatedIssuers"],0)
        self.assertEqual(r["skips"]["already_acquired"],1)
    def test_other_revenue_elements_are_kept_separately(self):
        d=report();del d["facts"]["d"]
        d["facts"]["r"]=fact("RevenueFromContractsWithCustomers",75)
        r=m.extract(d,F)
        self.assertEqual(r["metrics"]["revenueFromContracts"],"75")
        self.assertNotIn("revenue",r["metrics"])
        d["facts"]["d"]=fact("Revenue",80);d["facts"]["i"]=fact("InsuranceRevenue",5)
        r=m.extract(d,F)  # different totals under different elements never conflict
        self.assertEqual((r["metrics"]["revenue"],r["metrics"]["revenueFromContracts"],r["metrics"]["insuranceRevenue"]),("80","75","5"))
        self.assertEqual(r["conflictingFacts"],0)
    def test_profiles_from_an_older_extraction_are_read_once_more(self):
        a={"fxo_id":LEI+"-2025-12-31-ESEF-FI-0","period_end":END,"published":"2026-03-02",
           "json_url":"/example.json","error_count":0}
        doc={"included":[{"type":"entity","id":"1","attributes":{"identifier":LEI}}],
             "data":[{"type":"filing","attributes":a,"relationships":{"entity":{"data":{"id":"1"}}}}]}
        def first(url,limit):return doc if "/indexes/" in url else report()
        prior=m.collect({LEI:["a"]},date(2026,12,1),fetcher=first)
        old={**prior,"profiles":[{k:v for k,v in p.items() if k!="extractionVersion"} for p in prior["profiles"]]}
        fetched=[]
        def second(url,limit):
            fetched.append(url)
            return doc if "/indexes/" in url else report()
        r=m.collect({LEI:["a"]},date(2026,12,2),fetcher=second,prior=old)
        self.assertTrue(any("/indexes/" not in u for u in fetched))
        self.assertEqual(r["skips"]["re_extracted"],1)
        self.assertEqual(r["profiles"][0]["extractionVersion"],m.EXTRACTION_VERSION)
        def third(url,limit):
            if "/indexes/" not in url:raise AssertionError("read again after upgrade")
            return doc
        r=m.collect({LEI:["a"]},date(2026,12,3),fetcher=third,prior=r)
        self.assertEqual(r["skips"]["already_acquired"],1)
    def test_failed_reextraction_keeps_the_stored_profile(self):
        a={"fxo_id":LEI+"-2025-12-31-ESEF-FI-0","period_end":END,"published":"2026-03-02",
           "json_url":"/example.json","error_count":0}
        doc={"included":[{"type":"entity","id":"1","attributes":{"identifier":LEI}}],
             "data":[{"type":"filing","attributes":a,"relationships":{"entity":{"data":{"id":"1"}}}}]}
        prior=m.collect({LEI:["a"]},date(2026,12,1),fetcher=lambda u,l:doc if "/indexes/" in u else report())
        old={**prior,"profiles":[{k:v for k,v in p.items() if k!="extractionVersion"} for p in prior["profiles"]]}
        broken=report();broken["facts"]["h"]=fact("Assets",99,"2026-01-01T00:00:00")
        r=m.collect({LEI:["a"]},date(2026,12,2),fetcher=lambda u,l:doc if "/indexes/" in u else broken,prior=old)
        self.assertEqual(r["acceptedIssuers"],1)
        self.assertEqual(r["profiles"][0]["metrics"],old["profiles"][0]["metrics"])
    def test_429_stops_and_records_hold(self):
        a={"fxo_id":LEI+"-2025-12-31-ESEF-FI-0","period_end":END,"published":"2026-03-02",
           "json_url":"/example.json","error_count":0}
        doc={"included":[{"type":"entity","id":"1","attributes":{"identifier":LEI}}],
             "data":[{"type":"filing","attributes":a,"relationships":{"entity":{"data":{"id":"1"}}}}]}
        def limited(url,limit):
            if "/indexes/" in url:return doc
            raise HTTPError(url,429,"rate limited",{},None)
        r=m.collect({LEI:["a"]},date(2026,12,1),fetcher=limited)
        self.assertEqual(r["retryNotBefore"],"2026-12-02")
        self.assertEqual(r["runStatus"],"rate_limited")
        self.assertEqual(r["attemptedIssuers"],1)


    def test_multi_receipt_reference_dedup(self):
        inv=[{"id":"a","mic":"XSTO","figi":"f1","isin":None},{"id":"b","mic":"XOSL","figi":"f2","isin":None}]
        a={"listingId":"a","mic":"XSTO","figi":"f1","isin":"SE0000000001","lei":LEI,
           "status":"exact_candidate_join","reviewRequired":True,"pricePublicationAllowed":False}
        b={**a,"listingId":"b","mic":"XOSL","figi":"f2","isin":"NO0010096985"}
        self.assertEqual(m.reconcile_references(inv,[{"group":"nordic","records":[a]},
                  {"group":"euronext","records":[b]}]),{LEI:["a","b"]})
        self.assertEqual(m.reconcile_references(inv,[{"group":"nordic","records":[a]},
                  {"group":"nordic","records":[a|{"isin":"SE0000000002"}]}]),{})
    def test_reference_venue_and_review_scope(self):
        inv=[{"id":"a","mic":"XSTO","figi":"f1","isin":None}]
        a={"listingId":"a","mic":"XSTO","figi":"f1","isin":"SE0000000001","lei":LEI,
           "status":"exact_candidate_join","reviewRequired":True,"pricePublicationAllowed":False}
        self.assertEqual(m.reconcile_references(inv,[{"group":"euronext","records":[a]}]),{})
        self.assertEqual(m.reconcile_references(inv,[{"group":"nordic","records":[a|{"pricePublicationAllowed":True}]}]),{})

    def test_hold_preserves_prior_evidence_without_claiming_new_data(self):
        prior={"asOf":"2026-12-24","acceptedIssuers":5,"runStatus":"evaluated","profiles":[{"private":"not logged"}]}
        hold=m.hold_receipt(prior,date(2026,12,26),"daily_attempt_already_recorded")
        self.assertEqual(hold["priorAsOf"],"2026-12-24")
        self.assertTrue(hold["priorReadbackVerified"])
        self.assertFalse(hold["newAcquisition"])
        self.assertFalse(hold["publicPublication"])
        self.assertNotIn("profiles",hold)
        with self.assertRaises(ValueError):m.hold_receipt(prior,date(2026,12,23),"source_hold")

    def test_persistent_daily_claim(self):
        day=date(2026,12,2)
        with patch.object(m,"immutable_put",side_effect=["created","already_present"]) as put:
            self.assertTrue(m.claim_day(None,day))
            self.assertFalse(m.claim_day(None,day))
            a,b=put.call_args_list
            self.assertEqual(a.args,b.args)
            self.assertTrue(a.args[2].endswith("/2026-12-02.json"))
            self.assertEqual(a.args[3]["publicpublication"],"false")

    def test_coverage_review(self):
        row=m.combine([m.extract(report(),F)],[F],["a","b"])
        state={"asOf":"2026-12-05","profiles":[row],"runStatus":"evaluated"}
        out=m.coverage_review(state,{LEI:["a"],"other":["c"]},[{"id":"a","mic":"XHEL","sector":"Industry"},{"id":"b"},{"id":"c"}])
        self.assertEqual((out["matchedIssuers"],out["matchedListings"],out["missingIssuerProfiles"]),(1,1,1))
        self.assertEqual(out["metricsByIssuer"]["revenue"],1)
        self.assertFalse(out["publicPublication"])
        self.assertNotIn("profiles",out)
    def test_coverage_rejects_bad_period(self):
        row=m.combine([m.extract(report(),F)],[F],["a"])
        row["periodStart"]="2025-11-01"
        with self.assertRaises(ValueError):m.coverage_review({"asOf":"2026-12-05","profiles":[row]},{LEI:["a"]},[{"id":"a"}])

if __name__=="__main__":unittest.main()
