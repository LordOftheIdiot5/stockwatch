import sys,unittest
from datetime import datetime,timezone,date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from lseg_eligible_trade_n75 import review,choose_window
HEADER="instrumentIdentificationCode;instrumentIdentificationCodeType;mifidPrice;mifidQuantity;venueOfExecution;sourceVenue;priceCurrency;priceNotation;tradingDateAndTime;publicationDateAndTime;transactionIdentificationCode;type;mifidFlags\n"
NOW=datetime(2026,12,4,20,tzinfo=timezone.utc)
TARGETS={"GB0007980591":"BP","GB0009895292":"AZN"}
def row(code="GB0007980591",price="123.45",tid="one",flags="ALGO",trade="16:29:00",ccy="GBP"):
    return f"{code};;{price};10;XLON;1;{ccy};;2026-12-04T{trade}Z;2026-12-04T16:30:01Z;{tid};;{flags}\n"
def run(*rows):return review([(HEADER+"".join(rows)).encode()],TARGETS,date(2026,12,4),NOW)
class Eligible(unittest.TestCase):
    def test_numeric_and_exact(self):
        r=run(row(),row(code="GB0009895292",ccy="GBX",tid="two"))
        self.assertEqual(r["eligibleListings"],["BP"]);self.assertFalse(r["officialClose"]);self.assertNotIn("123.45",str(r))
    def test_correction_in_later_batch(self):
        r=review([(HEADER+row()).encode(),(HEADER+row(flags="CANC")).encode()],TARGETS,date(2026,12,4),NOW)
        self.assertEqual(r["eligibleCount"],0);self.assertEqual(r["blockedListings"],["BP"])
    def test_tied_conflict(self):self.assertEqual(run(row(),row(price="123.46",tid="two"))["ambiguousListings"],["BP"])
    def test_wrong_source_code(self):self.assertEqual(run(row().replace(";XLON;1;",";XLON;2;"))["eligibleCount"],0)
    def test_flags_and_bad_price(self):self.assertEqual(run(row(flags="BENC"),row(price="NaN",tid="two"))["eligibleCount"],0)
    def test_summer_local_window(self):
        d={"result":{"initialPayloadResponse":{"fileDetails":{"LSE Post-Trade Documents":[{"fileName":"XLON-post-2026-07-01T15_29.csv","fileKey":"fixture"},{"fileName":"XLON-post-2026-07-01T16_29.csv","fileKey":"bad"}]}}}}
        day,files=choose_window(d,datetime(2026,7,1,18,tzinfo=timezone.utc));self.assertEqual(len(files),1);self.assertEqual(files[0][2],"fixture")
if __name__=="__main__":unittest.main()
