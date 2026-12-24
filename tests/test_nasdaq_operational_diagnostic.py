import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from nasdaq_operational_diagnostic import sanitize,sanitize_connectivity
class DiagnosticTests(unittest.TestCase):
    def test_allowed_categories(self):
        self.assertEqual(sanitize({"status":"browser_http_422","paused":True,"errorKind":"timeout","revision":"browser-422-v2","elapsedMs":12000}),
            {"status":"browser_http_422","paused":True,"errorKind":"timeout","revision":"browser-422-v2","elapsedMs":12000})
    def test_v4_network_category_only(self):
        self.assertEqual(sanitize({"status":"navigation_timeout","stage":"navigation","paused":True,"revision":"navigation-network-v4","network":"failed_connection","completed":0}),
            {"status":"navigation_timeout","stage":"navigation","paused":True,"revision":"navigation-network-v4","network":"failed_connection","completed":0})
        self.assertNotIn("network",sanitize({"status":"navigation_timeout","network":"net::ERR_CONNECTION_RESET https://private"}))
    def test_no_raw_payload(self):
        self.assertEqual(sanitize({"status":"secret text","stage":"private URL","message":"secret","rows":[1,2],"token":"secret","elapsedMs":-1}),{"status":"unclassified"})
    def test_timestamp_only_when_valid_and_dated(self):
        self.assertEqual(sanitize({"status":"ok","checkedAt":"2026-12-07T17:00:00Z"})["checkedAt"],"2026-12-07T17:00:00+00:00")
        for value in ("private message","2026-12-07T17:00:00",None):
            self.assertNotIn("checkedAt",sanitize({"status":"ok","checkedAt":value}))
    def test_connectivity_metadata_only(self):
        doc={"schemaVersion":1,"scope":"worker_http_connectivity_only","method":"HEAD","status":"http_reachable","checkedAt":"2026-12-07T18:20:00Z","priorCheckedAt":"2026-12-02T08:02:48Z","httpStatus":200,"elapsedMs":200,"raw":"private"}
        result=sanitize_connectivity(doc)
        self.assertEqual(result["httpStatus"],200)
        self.assertNotIn("raw",result)
        with self.assertRaises(ValueError):sanitize_connectivity(dict(doc,status="private"))
    def test_accepted_stage(self):
        self.assertEqual(sanitize({"status":"download_stream_unsupported","stage":"download_stream","completed":2}),
                         {"status":"download_stream_unsupported","stage":"download_stream","completed":2})
if __name__=="__main__":unittest.main()
