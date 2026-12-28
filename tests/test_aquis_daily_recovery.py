import sys,unittest
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import aquis_daily_recovery as a
NOW=datetime(2026,12,2,12,tzinfo=timezone.utc)
HEADER="Trading date and time;Instrument identification code;Price;Price currency;Quantity;Venue of execution;Publication date and time;Transaction identification code;Flags;Price notation;Trading system\n"
BASE="2026-12-01T15:00:00Z;FI0009000681;4.50;EUR;100;AQEU;2026-12-01T15:00:01Z;abc;ALGO;MONE;CLOB\n"
class Recovery(unittest.TestCase):
    def setUp(self):
        self.inv=[{"id":"ref:XHEL:NOKIA","mic":"XHEL","isin":"FI0009000681","priceDate":None}]
        self.mapping,self.known=a.targets(self.inv,[])
    def parse(self,*rows):
        return a.select((HEADER+"".join(rows)).encode(),self.mapping,self.known,NOW)
    def test_candidate(self):
        rows,s=self.parse(BASE)
        self.assertEqual((rows[0]["mic"],rows[0]["executionMic"],rows[0]["date"]),("XHEL","AQEU","2026-12-01"))
        self.assertFalse(rows[0]["publicApproved"]);self.assertEqual(s["missingBaselineCandidates"],1)
    def test_latest_trade(self):
        newer=BASE.replace("15:00","16:00").replace("4.50","4.60").replace("abc","def")
        self.assertEqual(self.parse(BASE,newer)[0][0]["price"],"4.60")
    def test_correction_withholds(self):
        self.assertEqual(self.parse(BASE,BASE.replace("ALGO","CANC"))[0],[])
    def test_currency_mismatch(self):
        self.assertEqual(self.parse(BASE.replace(";EUR;",";SEK;"))[0],[])
    def test_wrong_date(self):
        with self.assertRaises(ValueError):self.parse(BASE.replace("2026-12-01","2026-12-02"))
    def test_ambiguous_listing(self):
        mapping,_=a.targets(self.inv+[{"id":"other","mic":"XHEL","isin":"FI0009000681"}],[])
        self.assertEqual(mapping,{})
    def test_unknown_schema(self):
        with self.assertRaises(ValueError):a.schema("foo,bar,baz")
    def test_conflicting_trade_id(self):
        self.assertEqual(self.parse(BASE,BASE.replace("4.50","4.51"))[0],[])
    def test_native_export(self):
        definition='{{"msgType_":8,"length_":80,"seqNo_":1},"security_":{"securityId_":7,"isin_":"FI0009000681","currency_":"EUR","mic_":"XHEL"}}'
        trade='{{"msgType_":5,"length_":54,"seqNo_":2},"securityId_":7,"price_":4.5,"timestamp_":"2026-12-01T15:00:00Z","mic_":"AQEU"}'
        r=a.native_review((definition+"\n"+trade+"\n").encode(),self.mapping,self.known)
        self.assertEqual(r["definitions"],1)
        self.assertEqual(r["tradeSecurityIds"],1)
        self.assertEqual(r["exactIdentityTradeMatches"],1)
        self.assertEqual(r["validatedPrices"],0)
        self.assertEqual(r["unparsedMessages"],0)
    def test_duplicate_native_key(self):
        with self.assertRaises(ValueError):a.native_fields('{{"msgType_":5,"msgType_":8}}')
    def test_native_time_shapes(self):
        for value in ("20261201T15:00:00.123456789","20261201T150000.123456789Z","2026-12-01T15:00:00.123456789Z"):
            dt=a.native_timestamp(value)
            self.assertEqual(dt.isoformat(),"2026-12-01T15:00:00.123456+00:00")
        self.assertEqual(a.native_timestamp("1796137200000000000").tzinfo,timezone.utc)
        with self.assertRaises(ValueError):a.native_timestamp("20261201")
    def test_unquoted_compact_native_time(self):
        d=a.native_fields('{{"msgType_":5},"timestamp_":20261201T15:00:00.123456789,"pubTimestamp_":20261201T15:00:00.123456999}')
        self.assertEqual(d["timestamp"],"20261201T15:00:00.123456789")
        self.assertIn("pubtimestamp",d)
    def native_candidates(self,*trades):
        definition='{{"msgType_":8},"security_":{"securityId_":7,"isin_":"FI0009000681","currency_":"EUR","mic_":"XHEL","testStock_":0,"isPricedAsRate_":0,"tradeable_":1}}'
        return a.native_daily_candidates(("\n".join((definition,*trades))+"\n").encode(),self.mapping,self.known,NOW)
    def native_trade(self,ref=1,price="4.50000",kind=1,venue="AQEU",hour=15):
        return ('{{"msgType_":5},"securityId_":7,"tradeRef_":%d,"price_":%s,"quantity_":100,"tradeType_":%d,"mic_":"%s","timestamp_":20261201T%02d:00:00.123456+00:00,"pubTimestamp_":20261201T%02d:00:01.123456+00:00}'%(ref,price,kind,venue,hour,hour))
    def test_native_daily_candidate(self):
        rows,s=self.native_candidates(self.native_trade())
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["price"],"4.50000")
        self.assertEqual(rows[0]["executionMic"],"AQEU")
        self.assertEqual(s["missingBaselineCandidates"],1)
        self.assertFalse(rows[0]["publicApproved"])
        self.assertFalse(rows[0]["regulatoryFlagsVerified"])
    def test_native_exclude_benchmark_and_auction(self):
        rows,s=self.native_candidates(self.native_trade(),self.native_trade(2,"9.00000",5,hour=16),self.native_trade(3,"9.00000",6,"AQEA",16))
        self.assertEqual(rows[0]["price"],"4.50000")
        self.assertEqual(s["excludedTradeTypesOrVenues"],2)
    def test_native_bust(self):
        rows,s=self.native_candidates(self.native_trade(),self.native_trade(2,"9.00000",hour=16),'{{"msgType_":6},"securityId_":7,"tradeRef_":2}')
        self.assertEqual(rows[0]["price"],"4.50000")
        self.assertEqual(s["bustedTradesExcluded"],1)
    def test_native_conflict(self):
        rows,s=self.native_candidates(self.native_trade(),self.native_trade(1,"4.60000"))
        self.assertEqual(rows,[])
        self.assertEqual(s["conflictingTradeReferences"],1)
    def test_native_no_unscaled_price(self):
        rows,s=self.native_candidates(self.native_trade(price="450000"))
        self.assertEqual(rows,[])
        self.assertEqual(s["invalidPriceOrQuantity"],1)
    def test_native_undated_and_bust_only(self):
        with self.assertRaisesRegex(ValueError,"definitions only"):self.native_candidates()
        with self.assertRaisesRegex(ValueError,"busts without trades"):
            self.native_candidates('{{"msgType_":6},"securityId_":7,"tradeRef_":2}')

    def test_only_clean_definition_batches_yield_empty_evidence(self):
        with self.assertRaises(a.DefinitionsOnly) as caught:
            self.native_candidates()
        self.assertEqual(caught.exception.count,1)
        for bad in ["malformed", '{{"msgType_":8},"securityId_":7,"isin_":"BAD"}',
                    '{{"msgType_":6},"securityId_":7,"tradeRef_":2}']:
            with self.assertRaises(ValueError) as err:self.native_candidates(bad)
            self.assertNotIsInstance(err.exception,a.DefinitionsOnly)

    def test_native_conflicting_dates_and_corruption(self):
        valid=self.native_trade()
        for bad,reason in [(self.native_trade(2).replace("20261201","20261130"),"mixed trade dates"),
                           (self.native_trade(2).replace("20261201","20261301"),"invalid or out-of-window"),
                           ("malformed","header not recognized")]:
            for rows in [(bad,valid),(valid,bad)]:
                with self.assertRaisesRegex(ValueError,reason):self.native_candidates(*rows)

    def test_native_positive_evidence_excludes_busts(self):
        _,s=self.native_candidates(self.native_trade())
        self.assertEqual((s["verifiedTradeReferences"],s["nordicTradeReferences"]),(1,1))
        _,s=self.native_candidates(self.native_trade(),'{{"msgType_":6},"securityId_":7,"tradeRef_":1}')
        self.assertEqual(s.get("verifiedTradeReferences",0),0)

if __name__=="__main__":unittest.main()
