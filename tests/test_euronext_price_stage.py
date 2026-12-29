import csv,io,unittest,sys,zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from delayed_exchange import REQUIRED
from euronext_condition_evidence import FIELDS
from euronext_price_stage import stage,inspect,ELIGIBLE,EXCLUDED

PAIR=("NO0010096985","XOSL")
FIELDS_ALL=sorted(REQUIRED)+list(FIELDS)
A=("1","-","-","-","-","ALGO","-","-","MONE","")
B=("3","-","-","RFPT","-","-","-","-","MONE","")
assert A in ELIGIBLE and B in EXCLUDED
def trade(uid,at,price,flags=A,currency="NOK"):
    x=dict.fromkeys(FIELDS_ALL,"-")
    x.update(MifidInstrumentID=PAIR[0],Venue=PAIR[1],TradeUniqueIdentifier=uid,
        TradingDateTime=at,PublicationDateTime=at,
        MifidPrice=str(price),MifidQuantity="25",MifidCurrency=currency)
    x.update(dict(zip(FIELDS,flags)))
    return x
def ziprows(records,fields=FIELDS_ALL):
    buf=io.BytesIO();body=io.StringIO();body.write("Copyright Euronext\n")
    writer=csv.DictWriter(body,fieldnames=fields,delimiter=";")
    writer.writeheader();writer.writerows(records)
    with zipfile.ZipFile(buf,"w") as z:z.writestr("report.csv",body.getvalue())
    return buf.getvalue()
class Tests(unittest.TestCase):
    def test_monitor_only_confirms_validated_oslo_readback(self):
        from unittest.mock import patch
        import json
        valid=ziprows([trade('opaque','2026-11-19T15:00:00Z','9882.58')])
        def run(progress, receipt):
            with patch('euronext_price_stage.joined',return_value=({'OSL':{PAIR:['ID']}},1,0)),patch('builtins.print'):
                inspect({},[],fetch=lambda _:valid,monitor=progress,retain=lambda *a:receipt)
        progress={}
        with self.assertRaisesRegex(ValueError,'Invalid private archive receipt'):
            run(progress, {'publicPublication':False,'readbackVerified':False,'retainedObservations':1})
        self.assertEqual(progress['archive'],'failed')
        self.assertEqual(progress['dates'],{'2026-11-19':1})
        for private in ('opaque','9882.58',PAIR[0],'ID'):
            self.assertNotIn(private,json.dumps(progress))
        healthy={}
        run(healthy, {'publicPublication':False,'readbackVerified':True,'retainedObservations':1})
        self.assertEqual(healthy['archive'],'verified')
        self.assertEqual(healthy['dates'],progress['dates'])

    def test_monitor_preserves_private_success_on_display_failure_and_recovers(self):
        from unittest.mock import patch
        data=ziprows([trade("1","2026-11-19T15:00:00Z","100")])
        monitor={}
        def retain(*args):
            return {"publicPublication":False,"readbackVerified":True,"retainedObservations":1}
        def fail(*args):
            raise ValueError("private fixture")
        def run(display):
            with patch("euronext_price_stage.joined",return_value=({"OSL":{PAIR:["ID"]}},1,0)),patch("builtins.print"):
                inspect({},[],fetch=lambda _:data,monitor=monitor,retain=retain,display=display)
        with self.assertRaises(ValueError):
            run(fail)
        self.assertEqual((monitor["archive"],monitor["display"]),("verified","failed"))
        self.assertEqual(monitor["eligible"],1)
        self.assertNotIn("private fixture",str(monitor))
        run(lambda *a:{"displaySnapshotReadbackVerified":True})
        self.assertEqual((monitor["archive"],monitor["display"]),("verified","snapshot_verified"))
        run(lambda *a:{"displayStatus":"holiday_expired_no_publication"})
        self.assertEqual(monitor["display"],"holiday_hold")
        run(None)
        self.assertNotIn("display",monitor)

    def test_true_last_eligible_trade_not_later_off_book_price(self):
        rows=[trade("1","2026-11-19T15:00:00Z","100"),
              trade("2","2026-11-19T15:20:00Z","102"),
              trade("3","2026-11-19T15:50:00Z","999",B)]
        data,stats=stage(ziprows(rows),{PAIR:["ref:XOSL:EQNR"]})
        self.assertEqual(len(data),1)
        self.assertEqual(data[0]["lastTradePrice"],"102")
        self.assertEqual(data[0]["date"],"2026-11-19")
        self.assertEqual(data[0]["currency"],"NOK")
        self.assertFalse(data[0]["officialClose"])
        self.assertFalse(data[0]["publicPublicationAllowed"])
        self.assertEqual(data[0]["observedEligibleTrades"],2)
        self.assertEqual(stats["counts"]["derivedSessions"],1)
    def test_unknown_condition_blocks_entire_session(self):
        bad=list(A);bad[2]="CANC"
        data,stats=stage(ziprows([trade("1","2026-11-19T15:00:00Z","100"),
                                  trade("2","2026-11-19T15:30:00Z","101",tuple(bad))]),{PAIR:["ID"]})
        self.assertEqual(data,[])
        self.assertEqual(stats["quarantined"]["blocked"],1)
    def test_conflicting_trade_id_blocks(self):
        rows=[trade("1","2026-11-19T15:00:00Z","100"),
              trade("1","2026-11-19T15:00:00Z","900")]
        out,stats=stage(ziprows(rows),{PAIR:["ID"]})
        self.assertFalse(out);self.assertEqual(stats["counts"]["conflictingTradeIds"],1)
    def test_exact_duplicate_id_is_safe_but_not_double_counted(self):
        a=trade("1","2026-11-19T15:00:00Z","100")
        out,stats=stage(ziprows([a,a]),{PAIR:["ID"]})
        self.assertEqual(out[0]["observedEligibleTrades"],1)
    def test_mixed_currency_or_same_timestamp_conflict_blocks(self):
        rows=[trade("1","2026-11-19T15:00:00Z","100"),
              trade("2","2026-11-19T15:01:00Z","101",currency="EUR")]
        out,stats=stage(ziprows(rows),{PAIR:["ID"]})
        self.assertFalse(out);self.assertEqual(stats["quarantined"]["mixedCurrency"],1)
        rows=[trade("1","2026-11-19T15:00:00Z","100"),
              trade("2","2026-11-19T15:00:00Z","101")]
        out,stats=stage(ziprows(rows),{PAIR:["ID"]})
        self.assertFalse(out);self.assertEqual(stats["quarantined"]["ambiguousLastTrade"],1)
    def test_missing_fields_are_refused_not_assumed(self):
        fields=[f for f in FIELDS_ALL if f!="MmtMarketMechanism"]
        with self.assertRaisesRegex(ValueError,"mandatory condition"):stage(ziprows([],fields),{PAIR:["ID"]})
    def test_ambiguous_listing_rejected(self):
        with self.assertRaisesRegex(ValueError,"ambiguous"):stage(ziprows([]),{PAIR:["A","B"]})
    def test_empty_market_does_not_discard_valid_market(self):
        from unittest.mock import patch
        from euronext_last_trade_r2 import checked
        from euronext_free_display import project
        from datetime import datetime,timezone
        valid=ziprows([trade("1","2026-11-19T15:00:00Z","123.45")])
        bad=list(A);bad[2]="CANC"
        par=("FR0000120271","XPAR")
        row=trade("2","2026-11-19T15:00:00Z","99",tuple(bad),"EUR")
        row.update(MifidInstrumentID=par[0],Venue=par[1])
        files=iter([valid,ziprows([row])])
        calls=[]
        def retain(quotes,markets):
            self.assertEqual(list(checked(quotes,markets)),["OSL"])
            calls.append("retain")
            return {"publicPublication":False,"readbackVerified":True,"retainedObservations":1}
        def display(quotes,markets):
            doc=project(quotes,markets,[{"id":"ID","mic":"XOSL"}],datetime(2026,11,20,12,tzinfo=timezone.utc))
            self.assertEqual(len(doc["rows"]),1)
            calls.append("display")
            return {"currentDisplayRows":1}
        with patch("euronext_price_stage.joined",return_value=({"OSL":{PAIR:["ID"]},"PAR":{par:["P"]}},2,0)),patch("builtins.print"):
            result=inspect({},[],fetch=lambda url:next(files),retain=retain,display=display)
        self.assertEqual(calls,["retain","display"])
        self.assertEqual(result["emptyMarketsExcludedFromStorage"],["PAR"])
        self.assertEqual(result["markets"][1]["quarantined"]["blocked"],1)
        self.assertEqual(result["retainedPrivateDatedObservations"],1)
    def test_all_empty_markets_never_call_storage_or_display(self):
        from unittest.mock import patch,Mock
        retain=Mock();display=Mock()
        with patch("euronext_price_stage.joined",return_value=({"OSL":{PAIR:["ID"]}},1,0)),patch("builtins.print"):
            with self.assertRaisesRegex(ValueError,"No bounded derived observations"):
                inspect({},[],fetch=lambda url:ziprows([]),retain=retain,display=display)
        retain.assert_not_called();display.assert_not_called()
    def test_no_raw_or_price_data_leaked_from_summary(self):
        from unittest.mock import patch
        from euronext_price_stage import inspect
        queue={"queues":{"euronext":{"records":[{"id":"ref:XOSL:EQNR","mic":"XOSL","isin":PAIR[0],"identityStatus":"isin_and_mic"}]}}}
        def fetch(url):return ziprows([trade("1","2026-11-19T15:00:00Z","123.45")])
        with patch("builtins.print") as echo:
            result=inspect(queue,[],fetch=fetch)
        self.assertEqual(result["ephemeralDatedObservations"],1)
        self.assertEqual(result["publishedPrices"],0)
        self.assertFalse(result["internalArchiveWritten"])
        self.assertNotIn("123.45",str(echo.call_args))
        self.assertNotIn(PAIR[0],str(echo.call_args))
if __name__=="__main__":unittest.main()
