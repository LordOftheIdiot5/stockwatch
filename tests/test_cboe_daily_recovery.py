import csv,io,sys,unittest
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import cboe_daily_recovery as c
NOW=datetime(2026,12,3,7,tzinfo=timezone.utc)
ID="ref:XETR:BMW"
INV=[{"id":ID,"mic":"XETR","isin":"DE0005190003","priceDate":None}]
HEADER=["TradingDateTime","InstrumentID","Price","PriceCurrency","PriceNotation","Quantity","Venue","TradingSystem","PublicationDateTime","PublicationVenue","TransactionID","Flags"]
def row(tid="1",flags="ALGO",price="99.0000",hour="15",venue="CEUX"):
    return [f"2026-12-02 {hour}:00:00.123456","DE0005190003",price,"EUR","MONE","100",venue,"CLOB",f"2026-12-02 {hour}:00:01.123456",venue,tid,flags]
def raw(*rows):
    f=io.StringIO();w=csv.writer(f);w.writerow(HEADER);w.writerows(rows);return f.getvalue().encode()
class Cboe(unittest.TestCase):
    def run_review(self,*rows):
        targets,known=c.mapping(INV,[])
        return c.review(raw(*rows),targets,known,NOW)
    def test_exact(self):
        r=self.run_review(row())
        self.assertEqual((r["eligibleListings"],r["missingBaseline"],r["tradeDate"]),(1,1,"2026-12-02"))
        self.assertFalse(r["publicPublication"])
    def test_cancellation(self):
        r=self.run_review(row(),row(flags="CANC"))
        self.assertEqual(r["eligibleListings"],0)
    def test_amendment_withheld(self):
        r=self.run_review(row(),row(flags="AMND"))
        self.assertEqual(r["eligibleListings"],0)
    def test_conflicting_last_price(self):
        r=self.run_review(row(),row("2",price="100.0000"))
        self.assertEqual(r["eligibleListings"],0)
    def test_multi_listing_identity(self):
        t,_=c.mapping(INV+[{"id":"other","mic":"XPAR","isin":"DE0005190003"}],[])
        self.assertEqual(t,{})
    def test_non_price_trade_excluded(self):
        r=self.run_review(row(),row("2","NPFT",hour="16"))
        self.assertEqual(r["excluded"],1)
        self.assertEqual(r["eligibleListings"],1)
    def test_completed_day_ohlc(self):
        from cboe_eod import snapshot
        targets,known=c.mapping(INV,[])
        bars=[]
        c.review(raw(row("1",price="90.0000",hour="09"),row("2",price="105.0000",hour="10"),row("3",price="99.0000",hour="15"),row("4",price="999.0000",hour="16",flags="NPFT")),targets,known,NOW,eod=bars)
        self.assertEqual(len(bars),1)
        self.assertEqual([bars[0][k] for k in ("open","high","low","close")],["90.0000","105.0000","90.0000","99.0000"])
        self.assertFalse(bars[0]["officialClose"])
        url="https://cdn.cboe.com/data/europe/equities/delayed_data/eqt_trade_CEUX/abc/daily/eqt_trade_CEUX_20261202_daily.csv"
        self.assertEqual(snapshot(bars,NOW,url)["date"],"2026-12-02")
        with self.assertRaises(ValueError):snapshot(bars,NOW,url.replace("20261202","20261203"))
        with self.assertRaises(ValueError):snapshot([dict(bars[0],high="80.0000")],NOW,url)
    def test_prior_session_recovers_missing_without_overwriting_latest(self):
        current=[{"listingId":"A","date":"2026-12-02","mic":"XSTO"}]
        prior=[{"listingId":i,"date":"2026-12-01","mic":"XSTO"} for i in ("A","B","C","D")]
        r=c.prior_candidates(current,prior,{"C"},{"B","C"},NOW)
        self.assertEqual(r["additionalEligible"],2)
        self.assertEqual(r["recoveredListingIds"],["B"])
        self.assertEqual(r["combinedMissingRecovered"],1)
        self.assertFalse(r["published"])
        with self.assertRaises(ValueError):c.prior_candidates(current,[dict(prior[0],date="2026-11-25")],set(),set(),NOW)
    def test_prior_correction_withheld(self):
        targets,known=c.mapping(INV,[])
        withheld=set()
        c.review(raw(row(),row(flags="CANC")),targets,known,NOW,withheld=withheld)
        self.assertEqual(withheld,{ID})
    def test_eod_no_pr_write(self):
        from cboe_eod import publish
        with self.assertRaises(ValueError):publish({},{"GITHUB_REF":"refs/pull/313/merge","GITHUB_EVENT_NAME":"pull_request"})
    def test_expanded_inventory_actual_reviewed_pairs(self):
        import json
        root=Path(__file__).resolve().parents[1]
        base=json.loads((root/"data/listing-coverage-v1.json").read_text())["records"]
        expansion=json.loads((root/"data/grid-listing-expansion-v1.json").read_text())
        full=c.expanded_inventory(base,expansion)
        targets,known=c.mapping(full,[])
        added=[r for r in full if r["id"].startswith("grid:")]
        self.assertEqual({r["id"] for r in added},{"grid:XETR:ENR","grid:XSWX:RSGN"})
        self.assertEqual(targets[("DE000ENER6Y0","EUR")],"grid:XETR:ENR")
        self.assertEqual(targets[("CH1107979838","CHF")],"grid:XSWX:RSGN")
        with self.assertRaises(ValueError):c.expanded_inventory(base,{**expansion,"records":expansion["records"]+[expansion["records"][0]]})
if __name__=="__main__":unittest.main()
