import sys,unittest
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from euronext_daily_receipt import candidates_for_queue
class DailyReceipt(unittest.TestCase):
    def setUp(self):
        self.row={"id":"ref:XOSL:EQNR","mic":"XOSL","figi":"BBG000B1QYY3","isin":None,"identityStatus":"figi_and_mic"}
        self.c={"listingId":self.row["id"],"mic":"XOSL","figi":self.row["figi"],"isin":"NO0010096985","status":"exact_candidate_join","reviewRequired":True,"pricePublicationAllowed":False}
        self.queue={"queues":{"euronext":{"records":[self.row]}}}
        self.doc={"group":"euronext","source":"ESMA FIRDS","sourceDate":"2026-11-28","records":[self.c]}
    def test_exact_candidate(self):
        self.assertEqual(candidates_for_queue(self.queue,self.doc,date(2026,12,2)),[self.c])
    def test_known_identity_not_duplicated(self):
        self.row.update(isin=self.c["isin"],identityStatus="isin_and_mic")
        self.assertEqual(candidates_for_queue(self.queue,self.doc,date(2026,12,2)),[])
    def test_conflict_and_age(self):
        self.row["figi"]="different"
        with self.assertRaises(ValueError):candidates_for_queue(self.queue,self.doc,date(2026,12,2))
        self.row["figi"]=self.c["figi"]
        with self.assertRaises(ValueError):candidates_for_queue(self.queue,self.doc,date(2026,12,20))
if __name__=="__main__":unittest.main()
