import json,sys,unittest
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import nasdaq_delayed_display_pilot as p

NOW=datetime(2026,11,30,12,30,tzinfo=timezone.utc)
TARGET={("FI0009000681","XHEL"):{"listingId":"nokia","currency":"EUR"}}
def row(**kw):
    return {"instrument_id":"FI0009000681","venue":"XHEL","currency":"EUR",
            "trade_time":"2026-11-30T12:00:00Z","publication_time":"2026-11-30T12:01:00Z",
            "price":"10.25","quantity":"20","trade_id":"fixture1","flags":"FIXTURE_APPROVED",**kw}

class NasdaqPilotTests(unittest.TestCase):
    def select(self,rows):
        return p.select_latest(rows,TARGET,NOW,{"FIXTURE_APPROVED"})
    def test_latest_exact_and_label(self):
        d=self.select([row(),row(trade_id="fixture2",trade_time="2026-11-30T12:10:00Z",publication_time="2026-11-30T12:11:00Z",price="11.00")])
        self.assertEqual(len(d["candidates"]),1)
        self.assertEqual(d["candidates"][0]["price"],"11.00")
        self.assertEqual(d["candidates"][0]["label"],"Data Delayed 15 minutes")
        self.assertFalse(d["publicPublication"])
    def test_delay_currency_unknown_flags_and_naive_time_withhold(self):
        for bad in ({"publication_time":"2026-11-30T12:16:00Z"},{"currency":"SEK"},{"flags":"CANC"},{"trade_time":"2026-11-30T12:00:00"},{"trade_time":"2026-11-27T12:00:00Z"}):
            with self.subTest(bad=bad):
                self.assertEqual(self.select([row(),row(trade_id="fixture2",**bad)])["candidates"],[])
    def test_duplicate_and_equal_time_conflict(self):
        self.assertEqual(self.select([row(),row()])["counts"]["identical_duplicate"],1)
        self.assertEqual(self.select([row(),row(price="99")])["candidates"],[])
        self.assertEqual(self.select([row(),row(trade_id="fixture2",price="99")])["candidates"],[])
    def test_no_flag_policy_or_fuzzy_join(self):
        with self.assertRaises(ValueError):p.select_latest([row()],TARGET,NOW,set())
        self.assertEqual(self.select([row(venue="XSTO"),row(instrument_id="OTHER")])["candidates"],[])
    def test_source_probe_reports_no_prices(self):
        raw=("TradingDateTime;ISIN;Price;Quantity;MIC;PublicationDateTime;Currency;TradeUniqueIdentifier;Flags\n"
             "2026-11-30T12:00:00Z;FI0009000681;10.25;20;XHEL;2026-11-30T12:01:00Z;EUR;fixture1;CANC\n").encode()
        d=p.inspect_sample(raw,TARGET)
        self.assertEqual(d["matchedPilotListings"],1)
        self.assertEqual(d["matchCounts"]["currency_matched"],1)
        self.assertFalse(d["schemaAndFlagsReviewed"])
        self.assertNotIn("10.25",json.dumps(d))
        self.assertNotIn("fixture1",json.dumps(d))
    def test_actual_inventory_pilot_metadata(self):
        inventory=json.loads((p.ROOT/"data/listing-coverage-v1.json").read_text())
        pilot=json.loads((p.ROOT/"scripts/nasdaq_delayed_pilot_identities.json").read_text())
        targets=p.load_targets(inventory,pilot)
        self.assertEqual(len(targets),2)
        d=p.run(fetch=lambda url,limit:b"<html></html>")
        self.assertEqual(d["status"],"no_advertised_files")
        self.assertFalse(d["publicPublication"])
