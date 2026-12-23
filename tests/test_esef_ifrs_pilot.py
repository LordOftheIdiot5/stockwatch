import copy,sys,unittest,ssl
from unittest.mock import MagicMock, call, patch
from urllib.error import HTTPError, URLError
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import esef_ifrs_pilot as pilot
from esef_ifrs_pilot import extract,json_path,cohort
from test_esef_filing_index import fixture,LEI

NS={"i":"http://xbrl.ifrs.org/taxonomy/2025-03-27/ifrs-full","l":"http://standards.iso.org/iso/17442","u":"http://www.xbrl.org/2003/iso4217","fake":"https://example.org/ifrs-full"}
def fact(name="Revenue",period="2025-01-01T00:00:00/2026-01-01T00:00:00",value="1000"):
    return {"value":value,"decimals":-3,"dimensions":{"concept":"i:"+name,"entity":"l:"+LEI,"period":period,"unit":"u:NOK"}}
def report(facts):return {"documentInfo":{"documentType":"https://xbrl.org/2021/xbrl-json","namespaces":NS},"facts":facts}
class Downloads(unittest.TestCase):
    def response(self, body=b"ok", url=pilot.URL):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = body
        response.geturl.return_value = url
        return response

    def test_recover_index_and_report(self):
        for url in (pilot.URL, pilot.HOST + "/one.json"):
            success = self.response(url=url)
            with patch.object(pilot, "urlopen", side_effect=[
                    URLError(TimeoutError()), ConnectionResetError(), success]) as op, \
                    patch.object(pilot.time, "sleep") as pause:
                self.assertEqual(pilot.get(url, 20, float("inf")), b"ok")
                self.assertEqual([c.args[0].full_url for c in op.call_args_list], [url]*3)
                self.assertEqual(pause.call_args_list, [call(1), call(2)])
                success.read.assert_called_once_with(21)

    def test_exhausted(self):
        with patch.object(pilot, "urlopen", side_effect=TimeoutError()) as op, \
                patch.object(pilot.time, "sleep") as pause:
            with self.assertRaises(TimeoutError):
                pilot.get(pilot.URL, 20, float("inf"))
            self.assertEqual((op.call_count, pause.call_count), (3, 2))

    def test_no_retry_for_permanent_failures(self):
        for item, error in [
            (URLError(ssl.SSLCertVerificationError()), URLError),
            (HTTPError(pilot.URL, 404, "missing", {}, None), HTTPError),
            (URLError("unknown"), URLError),
            (self.response(url="https://example.org/"), ValueError),
            (self.response(b"123"), ValueError)
        ]:
            with patch.object(pilot, "urlopen", side_effect=[item]) as op, \
                    patch.object(pilot.time, "sleep") as pause:
                with self.assertRaises(error):
                    pilot.get(pilot.URL, 2, float("inf"))
                self.assertEqual(op.call_count, 1)
                pause.assert_not_called()

    def test_remaining_time_caps_timeout_and_backoff(self):
        with patch.object(pilot.time, "monotonic", return_value=8.5), \
                patch.object(pilot, "urlopen", side_effect=TimeoutError()) as op, \
                patch.object(pilot.time, "sleep") as pause:
            for deadline in (8, 9):
                with self.assertRaises(TimeoutError):
                    pilot.get(pilot.URL, 20, deadline)
            self.assertEqual(op.call_count, 1)
            self.assertEqual(op.call_args.kwargs["timeout"], 0.5)
            pause.assert_not_called()

    def test_short_cohort_fails(self):
        with patch.object(pilot, "targets"), patch.object(pilot, "get", return_value=b"{}"), \
                patch.object(pilot, "cohort", return_value=[{}]*11):
            with self.assertRaises(ValueError):
                pilot.main()

    def test_one_failed_report_fails_entire_cohort(self):
        rows = [dict(id=str(n), country="SE", url=pilot.HOST+f"/{n}.json",
                     lei=LEI, period="2025-12-31") for n in range(12)]
        with patch.object(pilot, "targets"), patch.object(pilot.time, "sleep"), \
                patch.object(pilot, "cohort", return_value=rows), patch("builtins.print"), \
                patch.object(pilot, "extract", return_value=({"Assets":{}}, {})), \
                patch.object(pilot, "get", side_effect=[b"{}", TimeoutError()]+[b"{}"]*11) as get:
            with self.assertRaises(SystemExit):
                pilot.main()
            self.assertEqual(get.call_count, 13)
            self.assertEqual(len({c.args[2] for c in get.call_args_list}), 1)

class Tests(unittest.TestCase):
    def test_exact_annual_and_instant(self):
        out,_=extract(report({"r":fact(),"a":fact("Assets","2026-01-01T00:00:00")}),LEI,"2025-12-31")
        self.assertEqual(set(out),{"Revenue","Assets"});self.assertEqual(out["Revenue"]["currency"],"NOK")
        self.assertEqual(out["Revenue"]["value"],"1000")
    def test_wrong_taxonomy_entity_currency_dimension_period(self):
        a=fact();a["dimensions"]["concept"]="fake:Revenue"
        b=fact();b["dimensions"]["entity"]="l:other"
        c=fact();c["dimensions"]["unit"]="u:NOK/u:USD"
        d=fact();d["dimensions"]["i:SegmentAxis"]="i:Segment"
        e=fact(period="2025-10-01T00:00:00/2026-01-01T00:00:00")
        out,counts=extract(report(dict(a=a,b=b,c=c,d=d,e=e)),LEI,"2025-12-31")
        self.assertEqual(out,{});self.assertEqual(sum(counts.values()),4)
    def test_conflicting_duplicates_withheld(self):
        out,counts=extract(report({"a":fact(),"b":fact(value="2000")}),LEI,"2025-12-31")
        self.assertEqual(out,{});self.assertEqual(counts["conflictingConcepts"],1)
    def test_identical_duplicates(self):
        a=fact();out,_=extract(report({"b":a,"a":copy.deepcopy(a)}),LEI,"2025-12-31")
        self.assertEqual(out["Revenue"]["factId"],"a")
    def test_invalid_amount_and_wrong_end(self):
        out,_=extract(report({"a":fact(value="NaN"),"b":fact("Assets","2025-12-31T00:00:00")}),LEI,"2025-12-31")
        self.assertEqual(out,{})
    def test_pilot_path_and_cohort(self):
        for p in ("//bad.org/x.json","/../x.json","/%2e%2e/x.json","/x.json?foo=bar","https://bad.org/x.json"):self.assertIsNone(json_path(p))
        d=fixture();out=cohort(d,{LEI:{"MOWI"}})
        self.assertEqual(len(out),1);self.assertEqual(out[0]["url"],"https://filings.xbrl.org/example.json")
        d["data"][0]["attributes"]["error_count"]=1
        self.assertEqual(cohort(d,{LEI:{"MOWI"}}),[])
