import json,sys,unittest
from pathlib import Path
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nasdaq_nordic_identity_bridge as b

def candidate(**kw):
    return {"listingId":"nokia","isin":"FI0009000681","mic":"XHEL",
            "figi":"BBG000BBWZ54","currency":"EUR","status":"exact_candidate_join",
            "reviewRequired":True,"pricePublicationAllowed":False,**kw}
HEADER="TradingDateTime;ISIN;Price;Quantity;MIC;PublicationDateTime;Currency;TradeUniqueIdentifier;Flags"
ROW="2026-11-30T12:00:00Z;FI0009000681;10.25;20;XHEL;2026-11-30T12:01:00Z;EUR;fixture1;CANC"

class BridgeTests(unittest.TestCase):
    def test_exact_candidate_and_currency_scope(self):
        targets,mics,excluded=b.target_map([candidate()])
        self.assertEqual(len(targets),1)
        self.assertEqual(mics,{"XHEL":1})
        self.assertEqual(excluded,{})
        self.assertEqual(b.target_map([candidate(currency="USD")])[2],{"nonpilot_currency":1})
    def test_invalid_or_duplicate_candidate(self):
        for rows in ([candidate(),candidate(listingId="other")],
                     [candidate(isin="FI0009000682")],
                     [candidate(pricePublicationAllowed=True)]):
            with self.assertRaises(ValueError):b.target_map(rows)
    def test_timeout_retry_and_denial(self):
        calls=[];pauses=[]
        def flaky(url,limit):
            calls.append(url)
            if len(calls)==1:raise TimeoutError()
            return b"ok"
        self.assertEqual(b.retry_read("fixture",1,flaky,pauses.append),b"ok")
        self.assertEqual((len(calls),pauses),(2,[3]))
        def denied(url,limit):raise HTTPError(url,403,"denied",None,None)
        with self.assertRaises(HTTPError):b.retry_read("fixture",1,denied,pauses.append)
        self.assertEqual(pauses,[3])
    def test_bounded_samples_and_no_trade_values(self):
        calls=[]
        def fetch(url,limit):
            calls.append(url)
            if len(calls)==1:
                return "".join(f'<a href="/download/NordicEquity-posttrade-2026-11-30T120{i}">file</a>' for i in range(5)).encode()
            return (HEADER+"\n"+ROW+"\n").encode()
        out=b.inspect_candidates([candidate()],fetch,lambda n:None)
        self.assertEqual((out["discoveredFiles"],out["sampledFiles"],len(calls)),(5,3,4))
        self.assertTrue(all(x["matchedCandidateListings"]==1 for x in out["samples"]))
        self.assertFalse(out["publicPublication"])
        self.assertNotIn("10.25",json.dumps(out))
        self.assertNotIn("FI0009000681",json.dumps(out))
        self.assertNotIn("fixture1",json.dumps(out))
    def test_unavailable_portal_and_existing_pipeline(self):
        def blocked(url,limit):raise TimeoutError()
        out=b.inspect_candidates([candidate()],blocked,lambda n:None)
        self.assertEqual(out["status"],"portal_unavailable")
        self.assertFalse(out["retentionEnabled"])
        def pipeline(group,retain_private,inspect_candidates):
            self.assertEqual(group,"nordic")
            self.assertFalse(retain_private)
            self.assertIs(inspect_candidates,b.inspect_candidates)
            return {"fixture":True}
        self.assertEqual(b.main(pipeline),{"fixture":True})
