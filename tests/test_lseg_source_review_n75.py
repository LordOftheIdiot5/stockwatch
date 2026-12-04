import sys,unittest
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from lseg_source_review_n75 import choose,inspect,safe_signed
class Lseg(unittest.TestCase):
    def test_select_latest_closing_files(self):
        def row(day,minute):
            name=f"XLON-post-{day}T16_{minute:02}.csv"
            return {"fileName":name,"fileKey":name}
        rows=[row("2026-12-03",30),row("2026-12-04",30),row("2026-12-04",29)]
        d={"result":{"initialPayloadResponse":{"fileDetails":{"LSE Post-Trade Documents":rows}}}}
        self.assertEqual(len(choose(d,datetime(2026,12,4,19,tzinfo=timezone.utc))),2)
    def test_only_exact_ids_and_no_price_export(self):
        r=inspect(b"instrumentId;instrumentIdentificationCode;instrumentIdentificationCodeType;mifidPrice;venueOfExecution;priceCurrency\n999;GB0007980591;;123.45;XLON;GBX\n998;GB0009895292;ISIN;;XLON;GBP\nGB0007980591;UNKNOWN;;99;XLON;GBP\n997;GB0009895292;;99;XOFF;GBP\n",{"GB0007980591":"BP","GB0009895292":"AZN"})
        self.assertEqual(r["matched"],{"BP"})
        self.assertNotIn("123.45",str(r))
    def test_blank_type_exact_and_numeric_only(self):
        head=b"instrumentIdentificationCode;instrumentIdentificationCodeType;mifidPrice;venueOfExecution;priceCurrency\n"
        rows=b"GB0007980591;;12.30;XLON;GBP\nGB0009895292;OTHR;99;XLON;GBP\nGB0009895292;ISIN;NaN;XLON;GBP\nGB0009895292;ISIN;-1;XLON;GBP\nGB0007980592;;99;XLON;GBP\n"
        r=inspect(head+rows,{"GB0007980591":"BP","GB0009895292":"AZN","GB0007980592":"INVALID"})
        self.assertEqual(r["matched"],{"BP"})
        self.assertEqual(r["blankTypeMatches"],["BP"])
        self.assertEqual(r["identifierTypes"]["blank"],1)
        self.assertNotIn("12.30",str(r))
    def test_bad_host(self):
        with self.assertRaises(ValueError):safe_signed("https://example.com/file")
if __name__=="__main__":unittest.main()
