import json,sys,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nasdaq_delayed_public as n
NOW=datetime(2026,12,1,11,50,tzinfo=timezone.utc)
T={"id":"ref:XSTO:ABB","name":"ABB","symbol":"ABB","mic":"XSTO","currency":"SEK","isin":"CH0012221716","orderbook":"TX291"}
def row(**kw):
    return {"isin":T["isin"],"publicationVenue":"XSTO","executionVenue":"XSTO","ccy":"SEK","name":"ABB","txnIdCode":"000465220","cancelled":"","orderbook":"On","priceNotation":"MONE","mmtFlag":"12-------PH---","executionTime":"2026-12-01T12:33:36+0100","publicationTime":"2026-12-01T12:33:36+0100","price":"841.60","volume":"60",**kw}
def obj(rows):
    return {"status":{"timestamp":"2026-12-01T12:50:00+0100","rCode":200},"data":{"trades":{"rows":rows}}}
class Tests(unittest.TestCase):
    def test_exact_price_delay(self):
        r=n.select(obj([row()]),T,NOW)
        self.assertEqual(r["price"],"841.60");self.assertEqual(r["tradeTime"],"2026-12-01T11:33:36+00:00")
        for bad in ({"publicationTime":"2026-12-01T12:36:00+0100"},{"ccy":"USD"},{"executionVenue":"MSTO"},{"isin":"OTHER"},{"cancelled":"true"},{"orderbook":"Off"}):
            self.assertIsNone(n.select(obj([row(**bad)]),T,NOW),bad)
    def test_cancelled_and_conflicting_trade_ids(self):
        self.assertIsNone(n.select(obj([row(),row(cancelled="true")]),T,NOW))
        self.assertIsNone(n.select(obj([row(),row(price="999")]),T,NOW))
    def test_skip_offbook_and_ambiguous_second(self):
        older=row(txnIdCode="older",executionTime="2026-12-01T12:31:00+0100",publicationTime="2026-12-01T12:31:00+0100",price="840.00")
        r=n.select(obj([row(),row(txnIdCode="other",price="842"),older]),T,NOW)
        self.assertEqual(r["price"],"840.00")
        r=n.select(obj([row(),row(txnIdCode="off",orderbook="Off",price="1")]),T,NOW)
        self.assertEqual(r["price"],"841.60")
    def test_fixed_source_metadata_and_policy(self):
        n.check_policy(n.ROOT)
        rows=n.targets(n.ROOT,None)
        self.assertEqual(len(rows),24)
        self.assertIn("ref:XHEL:NOKIA",{r["id"] for r in rows})
        self.assertIn("ref:XSTO:ABB",{r["id"] for r in rows})
        self.assertEqual(len({(r["isin"],r["mic"]) for r in rows}),24)
        self.assertTrue(all(n.valid_isin(r["isin"]) for r in rows))
    def test_html_safe_and_empty(self):
        template=(n.ROOT/n.PAGE).read_text()
        r=n.select(obj([row()]),T,NOW)
        rendered=n.render(template,[{**r,"name":"<script>"}],NOW)
        self.assertIn("841.60 SEK",rendered)
        self.assertIn("&lt;script&gt;",rendered)
        self.assertNotIn("<!--NASDAQ_",rendered)
        self.assertIn("No eligible delayed trades",n.render(template,[],NOW))
