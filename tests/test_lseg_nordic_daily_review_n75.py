import sys,unittest,gzip
from pathlib import Path
from datetime import datetime,timezone,date
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from lseg_nordic_daily_review_n75 import discover,targets_for,review
NOW=datetime(2026,12,4,21,tzinfo=timezone.utc)
class Nordic(unittest.TestCase):
 def test_only_advertised_gzip_daily(self):
    doc={"result":{"initialPayloadResponse":{"fileDetails":{"Turquoise Europe Post-Trade Documents":[{"fileName":"TQEX-post-2026-12-04.csv.gz","fileKey":"fixture"},{"fileName":"TQEX-post-2026-12-04T16_25.csv.gz","fileKey":"minute"}]}}}}
    self.assertEqual(discover(doc,NOW)["TGHE"][2],"fixture")
 def test_exact_identity_currency(self):
    inv=[{"id":"a","mic":"XSTO","isin":"SE0000106270"},{"id":"b","mic":"XCSE","isin":"SE0000106270"}]
    targets=targets_for(inv,[],{"a"})
    self.assertEqual(targets,{("SE0000106270","SEK"):"a"})
    csv="instrumentIdentificationCode;priceCurrency;mifidPrice;venueOfExecution;tradingDateAndTime;publicationDateAndTime;mifidFlags\nSE0000106270;SEK;123.45;TGHE;2026-12-04T16:00:00Z;2026-12-04T16:00:01Z;ALGO\nSE0000106270;DKK;543.21;TGHE;2026-12-04T16:00:00Z;2026-12-04T16:00:01Z;ALGO\n"
    r=review(gzip.compress(csv.encode()),targets,"TGHE",date(2026,12,4),NOW)
    self.assertEqual(r["timestampMatches"],["a"]);self.assertNotIn("123.45",str(r));self.assertFalse(r["publicPublication"])
if __name__=="__main__":unittest.main()
