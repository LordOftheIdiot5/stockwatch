import sys,unittest,gzip
from pathlib import Path
from datetime import datetime,timezone,date
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from lseg_nordic_eligible_n75 import eligible
NOW=datetime(2026,12,4,22,tzinfo=timezone.utc)
TARGETS={("SE0000106270","SEK"):"a"}
HEADER="instrumentIdentificationCode;price;priceCurrency;priceNotation;quantity;tradingDateAndTime;publicationDateAndTime;transactionIdentificationCode;venueOfExecution;venueOfPublication;flags;tradingSystems;missingPrice\n"
def row(price="123.45",tid="one",mic="TQEX",pub="TQEX",flags="ALGO,,,",sys="CLOB",notation="MONE"):
    return f"SE0000106270;{price};SEK;{notation};10;2026-12-04T16:00:00Z;2026-12-04T16:00:01Z;{tid};{mic};{pub};{flags};{sys};\n"
def run(*rows,venue="TGHE"):return eligible(gzip.compress((HEADER+"".join(rows)).encode()),TARGETS,venue,date(2026,12,4),NOW)
class Test(unittest.TestCase):
 def test_lit_and_si(self):
    self.assertEqual(run(row())["eligibleListings"],["a"])
    self.assertEqual(run(row(mic="SINT",pub="ECEU"),venue="ECEU")["eligibleListings"],["a"])
    self.assertNotIn("123.45",str(run(row())))
 def test_special_notation_system(self):
    for r in (row(mic="TQEM"),row(flags="RFPT"),row(sys="PATS"),row(notation="PERC")):self.assertEqual(run(r)["eligibleListings"],[])
 def test_cancel_and_tie(self):
    self.assertEqual(run(row(),row(flags="CANC"))["blockedListings"],["a"])
    self.assertEqual(run(row(),row(price="123.46",tid="two"))["ambiguousListings"],["a"])
if __name__=="__main__":unittest.main()
