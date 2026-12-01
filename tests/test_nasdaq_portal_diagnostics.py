import json,sys,unittest
from pathlib import Path
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nasdaq_portal_diagnostics as p

class PortalTests(unittest.TestCase):
    def test_empty_expected_page_distinct_from_unexpected(self):
        def fetch(url,limit):
            if url==p.PORTALS["nordic_post"]:return b"<h3>Post-Trade Reports for Nordic Equity</h3><ul></ul>"
            return b"<html>not a report page</html>"
        r=p.probe(fetch,lambda x:None)
        self.assertEqual(r["portals"]["nordic_post"]["status"],"no_report_links_observed")
        self.assertEqual(r["portals"]["nordic_pre"]["status"],"unexpected_page")
        self.assertEqual(r["tradeFilesDownloaded"],0)
    def test_links_without_exporting_urls(self):
        def fetch(url,limit):
            return b'<h3>Post-Trade Reports for Nordic Equity</h3><a href="/download/NordicEquity-posttrade-2026-12-01T1200">report</a>'
        r=p.probe(fetch,lambda x:None)
        self.assertEqual(r["portals"]["nordic_post"]["recognizedPostTradeLinks"],1)
        self.assertNotIn("/download/",json.dumps(r))
        self.assertFalse(r["publicPublication"])
    def test_denial_stops_request_sequence(self):
        calls=[]
        def fetch(url,limit):
            calls.append(url);raise HTTPError(url,429,"throttled",None,None)
        r=p.probe(fetch,lambda x:None)
        self.assertEqual(len(calls),1)
        self.assertEqual(r["portals"]["nordic_post"]["httpStatus"],429)
