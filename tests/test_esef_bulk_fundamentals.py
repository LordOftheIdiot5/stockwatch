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

# Synthetic fixtures only. Context IDs here represent a separate review of the
# consolidated statements for the exact supplied bytes, not a naming convention.
class PrivatePackageTests(unittest.TestCase):
    @staticmethod
    def document():
        return f'''<html xmlns="http://www.w3.org/1999/xhtml"
            xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
            xmlns:x="http://www.xbrl.org/2003/instance" xmlns:ifrs="{N['ifrs']}"
            xmlns:iso="{N['iso4217']}" xmlns:ixt="http://www.xbrl.org/inlineXBRL/transformation/2020-02-12">
        <body><ix:header><ix:resources>
        <x:context id="I"><x:entity><x:identifier scheme="{N['lei']}">{LEI}</x:identifier></x:entity>
        <x:period><x:instant>2025-03-31</x:instant></x:period></x:context>
        <x:context id="D"><x:entity><x:identifier scheme="{N['lei']}">{LEI}</x:identifier></x:entity>
        <x:period><x:startDate>2024-04-01</x:startDate><x:endDate>2025-03-31</x:endDate></x:period></x:context>
        <x:unit id="money"><x:measure>iso:DKK</x:measure></x:unit>
        </ix:resources></ix:header>
        <ix:nonFraction contextRef="I" name="ifrs:Assets" unitRef="money" decimals="-3" scale="3"
        format="ixt:num-comma-decimal">1.200,5</ix:nonFraction>
        <ix:nonFraction contextRef="I" name="ifrs:Equity" unitRef="money" decimals="0">400500</ix:nonFraction>
        <ix:nonFraction contextRef="I" name="ifrs:Liabilities" unitRef="money" decimals="0">800000</ix:nonFraction>
        <ix:nonFraction contextRef="D" name="ifrs:ProfitLoss" unitRef="money" decimals="0" sign="-">1200</ix:nonFraction>
        <ix:nonFraction contextRef="D" name="ifrs:Revenue" unitRef="money" decimals="0">0</ix:nonFraction>
        </body></html>'''

    @staticmethod
    def package(*pairs):
        import io
        import zipfile
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as bundle:
            for name, data in pairs:
                bundle.writestr(name, data)
        return out.getvalue()

    def inspect(self, payload=None, **kwargs):
        import hashlib
        if payload is None:
            payload = self.document()
        if isinstance(payload, str):
            payload = payload.encode()
        review = dict(lei=LEI, periodStart="2024-04-01", periodEnd="2025-03-31", currency="DKK",
                      scope="consolidated", groupContexts=["D", "I"], sha256=hashlib.sha256(payload).hexdigest())
        return m.inspect_issuer_package(payload, {**review, **kwargs})

    def test_off_cycle_package_is_private_and_never_enters_collection(self):
        payload = self.package(("issuer/reports/Report.HTML", self.document()),
                               ("issuer/META-INF/preview.xhtml", "<bad/>"))
        with patch.object(m, "urlopen") as request, patch.object(m, "archive") as save, patch("builtins.print") as log:
            result = self.inspect(payload)
            request.assert_not_called()
            save.assert_not_called()
            log.assert_not_called()
        self.assertEqual(result["publication"], "private_review_only")
        self.assertEqual(result["metrics"], dict(netIncome="-1200", assets="1200500", equity="400500",
                                                  liabilities="800000", revenue="0"))
        self.assertEqual(result["periodEnd"], "2025-03-31")
        self.assertNotIn("<", str(result))

    def test_scope_is_not_inferred_from_undimensioned_facts(self):
        for updates, reason in [
            (dict(scope="issuer"), "scope"), (dict(groupContexts=[]), "scope"),
            (dict(groupContexts=["I"]), "scope"), (dict(groupContexts=["I", "D", "missing"]), "context"),
            (dict(sha256="0"*64), "digest"), (dict(lei="INVALID"), "identity"),
            (dict(currency="EUR"), "unit"), (dict(periodStart="2025-01-01"), "annual"),
            (dict(periodStart="2024-04-02"), "period"), (dict(periodEnd="2025-04-01"), "period")]:
            with self.subTest(updates=updates), self.assertRaisesRegex(ValueError, reason):
                self.inspect(**updates)

    def test_malformed_and_ambiguous_reports(self):
        body = self.document()
        for payload in [b"PK\x03\x04", b"<html/>", body[:-2],
                        '<!DOCTYPE html [<!ENTITY x SYSTEM "file:///unused">]>'+body,
                        self.package(("metadata.xml", body)),
                        self.package(("reports/a.xhtml", body), ("reports/b.htm", body)),
                        self.package(("reports/a.xhtml", body), ("reports/A.xhtml", body)),
                        self.package(("reports/a.xhtml", body), ("../preview", ""))]:
            with self.subTest(size=len(payload)), self.assertRaises(ValueError):
                self.inspect(payload)
        zipped = self.package(("reports/a.xhtml", body))
        with patch.object(m, "REPORT_LIMIT", 1000), self.assertRaisesRegex(ValueError, "size"):
            self.inspect(zipped)
        with patch.object(m, "LIMIT", 32), self.assertRaisesRegex(ValueError, "size"):
            self.inspect(zipped)

    def test_wrong_identity_unit_dimension_and_unsupported_amount(self):
        for before, after, reason in [
            (LEI, "549300EF0CDEQZBMA097", "identity"), (N['lei'], "urn:other", "scheme"),
            ("</x:entity>", "<x:segment/></x:entity>", "dimension"),
            ("</x:period>", "</x:period><x:scenario/>", "dimension"),
            ('id="I"', 'id="D"', "duplicate"),
            ('<x:measure>', '<x:measure>iso:USD</x:measure><x:measure>', "unit"),
            (N['iso4217'], "urn:other", "unit"), ("iso:DKK", "iso:EUR", "unit"),
            ("ifrs:Assets", "ifrs:Equity", "conflict"),
            ("ifrs:ProfitLoss", "ifrs:ProfitLossAttributableToOwnersOfParent", "core"),
            ("800000", "800001", "balance"), ("1.200,5", "1.2.00,5", "amount"),
            ('scale="3"', 'scale="55"', "amount"), ('sign="-"', 'sign="+"', "amount"),
            ('sign="-"', 'target="other"', "target"),
            ('sign="-"', 'continuedAt="other"', "amount"),
            ('name="ifrs:Revenue"', 'xmlns:ifrs="urn:other" name="ifrs:Revenue"', "namespace")]:
            with self.subTest(change=before), self.assertRaisesRegex(ValueError, reason):
                self.inspect(self.document().replace(before, after))

    def test_equivalent_and_conflicting_duplicates_across_context_ids(self):
        body = self.document()
        context = body[body.index('<x:context id="D">'):body.index('<x:unit')].replace('id="D"', 'id="D2"')
        duplicate = ('<ix:nonFraction contextRef="D2" name="ifrs:ProfitLoss" decimals="0" '
                     'unitRef="money" scale="2" sign="-">12</ix:nonFraction>')
        body = body.replace("<x:unit", context+"<x:unit").replace("</body>", duplicate+"</body>")
        scopes = ["D", "I", "D2"]
        self.assertEqual(self.inspect(body, groupContexts=scopes)["metrics"]["netIncome"], "-1200")
        with self.assertRaisesRegex(ValueError, "conflict"):
            self.inspect(body.replace(">12<", ">13<"), groupContexts=scopes)
        with self.assertRaisesRegex(ValueError, "scope"):
            self.inspect(body)

    def test_prefix_on_sibling_does_not_authorize_fact_or_unit(self):
        for prefix in ["ifrs", "iso", "ixt"]:
            body = self.document()
            start = body.index("xmlns:"+prefix+"=")
            declaration = body[start:body.index('"', body.index('"', start)+1)+1]
            body = body.replace(declaration, "").replace("<body>", "<body><p "+declaration+"/>")
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                self.inspect(body)

    def test_precision_is_local_and_placeholders_fail_closed(self):
        from decimal import localcontext
        with localcontext() as ctx:
            ctx.prec = 3
            self.assertEqual(self.inspect()["metrics"]["assets"], "1200500")
            self.assertEqual(ctx.prec, 3)
            with self.assertRaisesRegex(ValueError, "balance"):
                self.inspect(self.document().replace(">800000<", ">800001<"))
        for ccy in ["XXX", "ZZZ", "UNK"]:
            with self.assertRaisesRegex(ValueError, "unit"):
                self.inspect(self.document().replace("iso:DKK", "iso:"+ccy), currency=ccy)
        for flag in ['xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:nil="true"',
                     'scale="-13"', 'precision="5"', 'format="ixt:unknown"']:
            with self.assertRaisesRegex(ValueError, "amount"):
                self.inspect(self.document().replace('sign="-"', flag))

    def test_document_limits_and_length(self):
        body = self.document()
        with self.assertRaisesRegex(ValueError, "complexity"):
            self.inspect(body.replace("<body>", "<body>"+"<div>"*130+"</div>"*130))
        with self.assertRaisesRegex(ValueError, "directory"):
            self.inspect(self.package(("reports/a.html", body))[:-3])
        with self.assertRaisesRegex(ValueError, "size"):
            self.inspect(self.package(("reports/a.html", body+" "*1200000)))

    def reviewed_doc(self):
        body = self.document().replace('decimals="-3"', 'decimals="-2"').replace("1.200,5", "1\u00a0200,5")
        body = body.replace("</ix:header>", "</ix:header><h2 id='b'><span>Koncernens</span> balansr\u00e4kning</h2>")
        for tag in ("Assets", "Equity", "Liabilities", "ProfitLoss", "Revenue"):
            body = body.replace('name="ifrs:'+tag+'"', 'id="line'+tag+'" name="ifrs:'+tag+'"')
        return body.replace('<ix:nonFraction contextRef="D"',
                            '<h2 id="p">Consoli<span>dated </span>income statement</h2>'
                            '<ix:nonFraction contextRef="D"', 1)

    def reviewed(self, text=None, extra=(), **changes):
        import hashlib
        body = (text or self.reviewed_doc()).encode()
        primary = "issuer/reports/main.xhtml"
        payload = self.package((primary, body), *extra)
        proof = dict(lei=LEI, periodStart="2024-04-01", periodEnd="2025-03-31", currency="DKK",
                     scope="consolidated", groupContexts=["D", "I"], sha256=hashlib.sha256(payload).hexdigest(),
                     primaryMember=primary, primarySha256=hashlib.sha256(body).hexdigest(),
                     lineHeadings=dict(lineAssets="b", lineEquity="b", lineLiabilities="b",
                                       lineRevenue="p", lineProfitLoss="p"))
        return m.review_issuer_lines(payload, {**proof, **changes})

    def test_pinned_private_primary_and_swedish_statement(self):
        preview = "issuer/reports/main_preview.xhtml"
        side = "__MACOSX/issuer/reports/._main.xhtml"
        double = b"\x00\x05\x16\x07\x00\x02\x00\x00"+bytes(64)
        extra = [(preview, "<html/>"), (side, double)]
        with patch.object(m, "urlopen") as request, patch.object(m, "archive") as save:
            with patch.object(m, "REPORT_LIMIT", 4):
                result = self.reviewed(extra=extra, previewMember=preview)
            request.assert_not_called()
            save.assert_not_called()
        self.assertEqual(result["publication"], "private_review_only")
        self.assertEqual(len(result["lines"]), 5)
        assets = next(r for r in result["lines"] if r["metric"] == "assets")
        self.assertEqual((assets["reported"], assets["decimals"], assets["scale"]), ("1200.5", -2, 3))
        self.assertIn("lineAssets", assets["locator"])
        self.assertIn("#b", assets["locator"])
        self.assertEqual(result["metrics"]["netIncome"], "-1200")
        with self.assertRaises(ValueError):
            self.inspect(self.package(("issuer/reports/main.xhtml", self.reviewed_doc()), *extra))
        with patch.object(m, "PRIVATE_REPORT_LIMIT", 512), self.assertRaises(ValueError):
            self.reviewed()

    def test_private_primary_refuses_ambiguity_and_unpinned_preview(self):
        preview = "issuer/reports/main_preview.xhtml"
        for path in (preview, "issuer/reports/other.xhtml", "issuer/reports/MAIN.XHTML",
                     "../other", "issuer/reports/._main.xhtml", "__MACOSX/issuer/reports/._main.xhtml"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.reviewed(extra=[(path, self.reviewed_doc())])
        for updates in (dict(sha256="0"*64), dict(primarySha256="a"*64),
                        dict(primaryMember="issuer/reports/main_preview.xhtml"), dict(previewMember=preview),
                        dict(verified=False), dict(currency="USD"), dict(groupContexts=["D"])):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                self.reviewed(**updates)

    def test_per_line_heading_and_precision_are_mandatory(self):
        for old, new in [('Koncernens', 'Moderbolagets'), ('income statement', 'parent income statement'),
                         ('<h2 id="p">', '<h2 hidden="" id="p">'),
                         ('id="lineProfitLoss"', 'id="other"'), ('decimals="-2"', 'decimals="-3"'),
                         ('1\u00a0200,5', '12 00,5'), ('decimals="0"', 'decimals="INF"'),
                         ('id="lineRevenue"', 'id="lineAssets"'),
                         ('</ix:header>', '</ix:header><h2>Parent</h2><p hidden="">')]:
            with self.subTest(change=new), self.assertRaises(ValueError):
                self.reviewed(self.reviewed_doc().replace(old, new))
        for claims in ({}, {"lineRevenue":"b"}, {"lineAssets":"p"}, {"unknown":"b"}):
            with self.subTest(claims=claims), self.assertRaises(ValueError):
                self.reviewed(lineHeadings=claims)
        held = self.reviewed(lineHeadings={"lineAssets":"b"})
        self.assertEqual(held["metrics"], {"assets":"1200500"})
        self.assertEqual(len(held["lines"]), 1)

    def test_parent_section_or_conflicting_proof_cannot_inherit_heading(self):
        doc = self.reviewed_doc()
        marker = '<ix:nonFraction contextRef="D" id="lineRevenue"'
        for parent in ('<h2>Parent company statement</h2>', '<p>Moderbolagets resultatr\u00e4kning</p>',
                       '<div>Income statement of the parent company</div>',
                       '<p>Company financial statements</p>', '<div>Standalone balance sheet</div>',
                       '<p>Income statement - <span>company only</span></p>'):
            with self.assertRaises(ValueError):
                self.reviewed(doc.replace(marker, parent + marker))
        dup = '<ix:nonFraction contextRef="D" name="ifrs:ProfitLoss" decimals="0" unitRef="money">88</ix:nonFraction>'
        with self.assertRaisesRegex(ValueError, "conflict"):
            self.reviewed(doc.replace("</body>",dup+"</body>"))

    def test_selected_lines_pass_the_annual_intake_without_reconstructing_missing_metrics(self):
        from financial_history import review_annual_balance
        proof = self.reviewed()
        pin = dict(lei=LEI, listingId="ref:XCSE:EXAMPLE", mic="XCSE", isin="NO0010063308",
                   currency="DKK", periodStart="2024-04-01", periodEnd="2025-03-31", verified=True)
        doc = dict(pin, scope="consolidated", sha256=proof["lines"][0]["sha256"], kind="annual_report",
                   published="2025-06-01", observed="2025-06-03", url="https://issuer.invalid/filing.zip")
        from decimal import Decimal
        facts = []
        for line in proof["lines"]:
            fact = {k:v for k, v in line.items() if k not in ("basis", "reported", "verified", "scale")}
            amount = Decimal(line["reported"]).scaleb(line["scale"])
            fact.update(isin=pin["isin"], listingId=pin["listingId"], mic=pin["mic"],
                        amount=format(amount, "f"), scale=0)
            facts.append(fact)
        result = review_annual_balance(as_of="2025-06-03", document=doc, facts=facts)
        self.assertEqual(result["metrics"], proof["metrics"])
        self.assertNotIn("cash", result["metrics"])
        self.assertFalse(result["publicPublication"])

    def test_intervening_nested_parent_section_and_ordinal_collision_are_held(self):
        doc = self.reviewed_doc()
        marker = '<ix:nonFraction contextRef="D" id="lineRevenue"'
        with self.assertRaises(ValueError):
            self.reviewed(doc.replace(marker, '<div><h3>Parent company</h3></div>'+marker))
        with self.assertRaises(ValueError):
            self.reviewed(doc.replace('id="p"', 'id="@1"'), lineHeadings={"lineRevenue":"@1"})
        with self.assertRaises(ValueError):
            self.reviewed(doc.replace("1\u00a0200,5", "1\u00a0200.5"))

if __name__=="__main__":unittest.main()
