import unittest
from nasdaq_reference_review import review
T={"listingId":"registry:XHEL:BBG000BBWZ54","mic":"XHEL","isin":"FI0009000681","figi":"BBG000BBWZ54","currency":"EUR","status":"exact_candidate_join","reviewRequired":True,"pricePublicationAllowed":False}
I={"id":T["listingId"],"mic":"XHEL","figi":T["figi"],"priceStatus":"missing"}
S={T["listingId"]:"NOKIA"}
class Review(unittest.TestCase):
    def test_reference_only(self):
        r=review([T],[I],S,[])
        self.assertEqual(r["counts"]["additional_candidate"],1);self.assertFalse(r["publicPublication"])
    def test_wrong_currency(self):
        r=review([{**T,"currency":"SEK"}],[I],S,[])
        self.assertEqual(r["counts"]["nonstandard_currency"],1)
    def test_conflict(self):
        f={"listingId":T["listingId"],"isin":"FI0009007132","mic":"XHEL","currency":"EUR","symbol":"NOKIA"}
        with self.assertRaises(ValueError):review([T],[I],S,[f])
    def test_duplicate(self):
        f={"listingId":"other","isin":T["isin"],"mic":"XHEL","currency":"EUR","symbol":"NOKIA"}
        with self.assertRaises(ValueError):review([T],[I],S,[f])
    def test_inventory_mismatch(self):
        r=review([T],[{**I,"figi":"other"}],S,[])
        self.assertEqual(r["counts"]["inventory_mismatch"],1)
if __name__=="__main__":unittest.main()
