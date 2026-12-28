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
class WindowChecks(unittest.TestCase):
    @staticmethod
    def doc(stamp):
        return {"result":{"initialPayloadResponse":{"fileDetails":{"LSE Post-Trade Documents":[
            {"fileName":"XLON-post-"+stamp+"T16_29.csv","fileKey":"fixture"}]}}}}

    def test_closed_or_missing_regular_session_does_not_roll_back(self):
        import lseg_eligible_trade_n75 as m
        for when in ("2026-12-24T18","2026-12-28T18","2026-12-29T06","2027-01-01T18"):
            now=datetime.fromisoformat(when).replace(tzinfo=timezone.utc)
            self.assertTrue(m.short_session(m.expected_day(now)))
        for now,offered in (("2026-12-29T18","2026-12-28"),("2026-12-23T18","2026-12-22"),
                            ("2026-12-24T18","2026-12-24")):
            with self.assertRaises(ValueError):
                choose_window(self.doc(offered),datetime.fromisoformat(now).replace(tzinfo=timezone.utc))
        self.assertEqual(choose_window(self.doc("2026-12-29"),datetime(2026,12,30,6,tzinfo=timezone.utc))[0],date(2026,12,29))

    def test_hold_before_fetch_and_safe_failure_stages(self):
        import lseg_eligible_trade_n75 as m
        import io,json
        from unittest.mock import patch
        from contextlib import redirect_stdout
        targets=[{"mic":"XLON","id":str(n),"isin":str(n)} for n in range(6)]
        with patch.object(m,"ROOT") as root,patch.object(m,"valid_isin",return_value=True), \
                patch.object(m,"read") as read,patch("lseg_current_n75.publish") as publish:
            (root/"data/listing-coverage-v1.json").read_text.return_value=json.dumps({"records":targets})
            out=io.StringIO()
            with redirect_stdout(out):m.run(datetime(2026,12,28,18,tzinfo=timezone.utc),True)
            self.assertIn("short_session_no_window",out.getvalue())
            read.assert_not_called();publish.assert_not_called()
            for stage,error in (("inventory_download",OSError("fixture-private")),
                                ("inventory_validation",None)):
                read.side_effect=error
                read.return_value=b"fixture-private"
                out=io.StringIO()
                with redirect_stdout(out),self.assertRaises(SystemExit) as failure:m.run(NOW,True)
                self.assertEqual(failure.exception.code,1)
                self.assertIn(stage,out.getvalue());self.assertNotIn("fixture-private",out.getvalue())
            publish.assert_not_called()
            read.return_value=json.dumps(self.doc("2026-12-04"))
            def select(*args):
                args[-1].append({"id":"synthetic"})
                return {}
            publish.side_effect=ValueError("fixture-private")
            out=io.StringIO()
            with patch.object(m,"review",side_effect=select),patch("lseg_current_n75.snapshot"), \
                    redirect_stdout(out),self.assertRaises(SystemExit):m.run(NOW,True)
            publish.assert_called_once()
            self.assertIn("storage",out.getvalue());self.assertNotIn("fixture-private",out.getvalue())

if __name__=="__main__":unittest.main()
