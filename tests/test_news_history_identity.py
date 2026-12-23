import unittest
from scripts.news_history_identity import resolver
class IdentityTest(unittest.TestCase):
    def test_routes(self):
        r=resolver([{"id":"NEW","name":"Example AB","listingIds":["NEW"],"selectionAliases":["OLD","OTHER"]},{"id":"OTHER","name":"Other AB"}])
        for ticker,status,company in [("NEW","exact","NEW"),("OLD","historical_alias","NEW"),("OTHER","identity_conflict",None),("UNKNOWN","name_review",None)]:
            x=r({"ticker":ticker,"name":"Example AB"});self.assertEqual((x["status"],x["companyId"]),(status,company));self.assertEqual(x["originalTicker"],ticker)
        self.assertEqual(r({"ticker":"X"})["status"],"unresolved")
