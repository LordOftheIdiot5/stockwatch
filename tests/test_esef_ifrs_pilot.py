import copy,sys,unittest,ssl,json
from http.client import HTTPResponse, RemoteDisconnected
from io import BytesIO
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
    def setUp(self):
        factory = patch.object(pilot, "HTTPSConnection")
        self.open = factory.start()
        self.addCleanup(factory.stop)
        self.connection = self.open.return_value
        sleep = patch.object(pilot.time, "sleep")
        self.pause = sleep.start()
        self.addCleanup(sleep.stop)
        self.client = pilot.FilingClient(float("inf"))
        self.addCleanup(self.client.close)

    def response(self, body=b"ok", status=200, headers=None):
        # Use Python's real bounded HTTP reader, including its silent early EOF.
        if headers is None:
            headers = f"Content-Length: {len(body)}"
        stream = MagicMock()
        stream.makefile.return_value = BytesIO(
            f"HTTP/1.1 {status} test\r\n{headers}\r\n\r\n".encode() + body)
        response = HTTPResponse(stream)
        response.begin()
        return response

    def test_recover_index_and_report(self):
        for url in (pilot.URL, pilot.HOST + "/one.json"):
            with self.subTest(url=url):
                self.open.reset_mock()
                self.pause.reset_mock()
                first, second, third = MagicMock(), MagicMock(), MagicMock()
                self.open.side_effect = [first, second, third]
                first.request.side_effect = TimeoutError()
                second.getresponse.side_effect = ConnectionResetError()
                third.getresponse.return_value = self.response()
                self.assertEqual(self.client.get(url, 20), b"ok")
                for conn in (first, second, third):
                    self.assertEqual(conn.request.call_args.args[:2], ("GET", url[len(pilot.HOST):]))
                first.close.assert_called_once()
                second.close.assert_called_once()
                self.assertEqual(self.pause.call_args_list, [call(1), call(2)])
                self.client.close()

    def test_exhausted(self):
        self.connection.getresponse.side_effect = RemoteDisconnected()
        with self.assertRaises(RemoteDisconnected):
            self.client.get(pilot.URL, 20)
        self.assertEqual((self.open.call_count, self.pause.call_count), (3, 2))
        self.assertEqual(self.connection.close.call_count, 3)

    def test_partial_content_length_retried_on_a_new_connection(self):
        self.connection.getresponse.side_effect = [
            self.response(b"{}", headers="Content-Length: 6"), self.response(b'{"a":1}')]
        self.assertEqual(self.client.get(pilot.URL, 20), b'{"a":1}')
        self.assertEqual(self.open.call_count, 2)
        self.connection.close.assert_called_once()
        self.pause.assert_called_once_with(1)

    def test_closed_connection(self):
        self.connection.getresponse.side_effect = [
            self.response(headers="Connection: close\r\nContent-Length: 2"), self.response()]
        for _ in range(2):
            self.assertEqual(self.client.get(pilot.URL, 2), b"ok")
        self.assertEqual(self.open.call_count, 2)
        self.pause.assert_not_called()

    def test_failed_reuse(self):
        self.connection.request.side_effect = [None, BrokenPipeError(), None]
        self.connection.getresponse.side_effect = [self.response(), self.response()]
        self.assertEqual(self.client.get(pilot.URL, 2), b"ok")
        self.assertEqual(self.client.get(pilot.HOST + "/report.json", 2), b"ok")
        self.assertEqual(self.open.call_count, 2)
        self.pause.assert_called_once_with(1)

    def test_no_retry_for_http_status_or_tls_failures(self):
        errors = [ssl.SSLCertVerificationError(), ssl.SSLError(), URLError("unknown")]
        for item in errors + [self.response(status=n, headers="Location: https://example.org/")
                              for n in (206, 301, 302, 307, 308, 401, 403, 404, 429, 503)]:
            with self.subTest(item=item):
                self.open.reset_mock()
                self.connection.getresponse.side_effect = [item]
                with self.assertRaises(type(item) if item in errors else HTTPError):
                    self.client.get(pilot.URL, 2)
                self.assertEqual(self.open.call_count, 1)
                self.connection.request.assert_called_once()
                self.connection.close.assert_called_once()
        self.pause.assert_not_called()

    def test_invalid_host_path_or_query_rejected_before_connect(self):
        for url in ("https://example.org/one.json", "http://filings.xbrl.org/one.json",
                    pilot.HOST + ".example.org/one.json", pilot.HOST + ":443/one.json",
                    pilot.HOST + "@example.org/one.json", pilot.HOST + "/a.json?x",
                    pilot.HOST + "/a.json#", pilot.HOST + "//example.org/a.json",
                    pilot.HOST + "/a.csv", pilot.HOST + "/%2e%2e/a.json"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.client.get(url, 2)
        self.open.assert_not_called()

    def test_bounds_and_bad_lengths(self):
        for headers in ("Content-Length: 3", "Content-Length: -1", "Content-Length: x",
                        "Content-Length: 2\r\nContent-Length: 3", "Connection: close",
                        "Transfer-Encoding: chunked\r\nContent-Length: 2"):
            with self.subTest(headers=headers):
                self.open.reset_mock()
                self.connection.getresponse.return_value = self.response(b"abc", headers=headers)
                with self.assertRaises(ValueError):
                    self.client.get(pilot.URL, 2)
                self.assertEqual(self.open.call_count, 1)
        self.pause.assert_not_called()

    def test_chunked_response(self):
        self.connection.getresponse.side_effect = [
            self.response(b"2\r\nok\r\n0\r\n\r\n", headers="Transfer-Encoding: chunked"),
            self.response(b"3\r\nabc\r\n0\r\n\r\n", headers="Transfer-Encoding: chunked")]
        self.assertEqual(self.client.get(pilot.URL, 2), b"ok")
        with self.assertRaises(ValueError):
            self.client.get(pilot.URL, 2)
        self.pause.assert_not_called()

    def test_remaining_time_caps_timeout_and_backoff(self):
        self.connection.request.side_effect = TimeoutError()
        with patch.object(pilot.time, "monotonic", return_value=8.5):
            for deadline in (8, 9):
                with self.assertRaises(TimeoutError):
                    pilot.FilingClient(deadline).get(pilot.URL, 20)
        self.assertEqual(self.open.call_count, 1)
        self.assertEqual(self.open.call_args.kwargs["timeout"], 0.5)
        self.pause.assert_not_called()

    def test_reused_socket_and_late_body(self):
        client = pilot.FilingClient(100)
        self.connection.getresponse.return_value = self.response()
        with patch.object(pilot.time, "monotonic", return_value=0) as clock:
            self.assertEqual(client.get(pilot.URL, 20), b"ok")
            clock.return_value = 99
            response = self.response()
            def late():
                clock.return_value = 100
                return response
            self.connection.getresponse.side_effect = late
            with self.assertRaises(TimeoutError):
                client.get(pilot.URL, 20)
            self.connection.sock.settimeout.assert_any_call(1)
        self.assertEqual(self.open.call_count, 1)
        self.pause.assert_not_called()

    def test_deadline_reached_during_body_read(self):
        client = pilot.FilingClient(100)
        response = self.response()
        read = response.read1
        self.connection.getresponse.return_value = response
        with patch.object(pilot.time, "monotonic", return_value=1) as clock:
            def finish_late(size):
                chunk = read(size)
                clock.return_value = 100
                return chunk
            response.read1 = finish_late
            with self.assertRaises(TimeoutError):
                client.get(pilot.URL, 20)
        self.connection.close.assert_called_once()
        self.pause.assert_not_called()

    def test_certificate_error_after_first_report_stops_run(self):
        with self.assertRaises(ssl.SSLCertVerificationError):
            self.pilot_run(self.reports(1) + [ssl.SSLCertVerificationError()])
        self.assertEqual(self.connection.request.call_count, 3)
        self.pause.assert_called_once_with(.5)
        self.connection.close.assert_called_once()

    def test_shared_download_deadline_and_limits(self):
        client = MagicMock()
        client.get.return_value = b"{}"
        client.deadline = 781
        with patch.object(pilot, "FilingClient", return_value=client) as create, \
                patch.object(pilot, "extract", return_value=({"Assets":{}}, {})):
            self.pilot_run([])
        create.assert_called_once_with(781)
        self.assertEqual(client.get.call_args_list, [call(pilot.URL, 64*1024**2)] + [
            call(pilot.HOST + f"/{n}.json", 32*1024**2) for n in range(12)])
        client.close.assert_called_once()

    def test_short_cohort_fails(self):
        self.connection.getresponse.return_value = self.response(b"{}")
        with patch.object(pilot, "targets"), patch.object(pilot, "cohort", return_value=[{}]*11):
            with self.assertRaises(ValueError):
                pilot.main()
        self.connection.close.assert_called_once()

    def pilot_run(self, responses):
        rows = [dict(id=str(n), country="SE", url=pilot.HOST+f"/{n}.json",
                     lei=LEI, period="2025-12-31") for n in range(12)]
        self.connection.getresponse.side_effect = [self.response(b"{}")] + responses
        with patch.object(pilot, "targets"), patch.object(pilot, "cohort", return_value=rows), \
                patch.object(pilot.time, "monotonic", return_value=1), patch("builtins.print") as log:
            pilot.main()
            return json.loads(log.call_args.args[0].split(" ", 1)[1])

    def reports(self, n):
        return [self.response(json.dumps(report({"r":fact()})).encode()) for _ in range(n)]

    def test_all_twelve_one_connection_and_no_retention(self):
        result = self.pilot_run(self.reports(12))
        self.open.assert_called_once_with("filings.xbrl.org", timeout=45)
        self.assertEqual(self.connection.request.call_count, 13)
        self.connection.close.assert_called_once()
        self.assertEqual(self.pause.call_args_list, [call(.5)]*12)
        self.assertEqual(result["inspected"], 12)
        self.assertEqual(result["candidateFacts"], 12)
        self.assertEqual(result["retainedFacts"], 0)
        self.assertEqual(result["financialFactsPublished"], 0)

    def test_one_failed_report_fails_entire_cohort(self):
        with self.assertRaises(SystemExit):
            self.pilot_run([TimeoutError()]*3 + self.reports(11))
        self.assertEqual(self.connection.request.call_count, 15)

    def test_access_refusal_stops_remaining_reports(self):
        with self.assertRaises(HTTPError):
            self.pilot_run([self.response(status=429)])
        self.assertEqual(self.connection.request.call_count, 2)
        self.pause.assert_not_called()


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
