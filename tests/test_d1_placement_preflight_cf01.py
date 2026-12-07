import sys,unittest
from pathlib import Path
from urllib.error import HTTPError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import d1_placement_preflight_cf01 as m
ENV={"GITHUB_REF":"refs/heads/main","GITHUB_EVENT_NAME":"push","CLOUDFLARE_ACCOUNT_ID":"a"*32,"CLOUDFLARE_API_TOKEN":"secret"}
def doc(names,total=None):
    rows=[{"name":n,"uuid":f"00000000-0000-0000-0000-{i+1:012x}"} for i,n in enumerate(names)]
    return {"success":True,"result":rows,"result_info":{"count":len(rows),"page":1,"total_count":len(rows) if total is None else total}}
class Placement(unittest.TestCase):
    def test_complete_present_absent_and_partial(self):
        for names,total,expected in [([m.PROPOSED],1,"present"),(["private-other"],1,"absent"),(["private-other"],2,"unknown")]:
            out=m.run(ENV,lambda *a:doc(names,total))
            self.assertEqual(out["proposedTarget"],expected)
            self.assertFalse(out["resourceCreated"]);self.assertFalse(out["sqlExecuted"])
            self.assertNotIn("private-other",str(out));self.assertNotIn("00000000-",str(out))
    def test_no_contact_untrusted_or_missing(self):
        for env in ({**ENV,"GITHUB_REF":"refs/heads/feature"},{**ENV,"CLOUDFLARE_API_TOKEN":""}):
            self.assertIn(m.run(env,lambda *a:self.fail("must not contact"))["status"],{"untrusted_ref","credentials_missing"})
    def test_denial_and_malformed_are_sanitized(self):
        def denied(*a):raise HTTPError("private URL",403,"private token",{},None)
        self.assertEqual(m.run(ENV,denied)["status"],"permission_denied")
        self.assertEqual(m.run(ENV,lambda *a:doc(["duplicate","duplicate"]))["status"],"invalid_inventory")
        self.assertEqual(m.run(ENV,lambda *a:{"success":True,"result":[]})["status"],"invalid_inventory")
    def test_prefer_dedicated_read_token(self):
        def get(account,token):
            self.assertEqual(token,"read-only");return doc([])
        self.assertEqual(m.run({**ENV,"CLOUDFLARE_D1_READ_TOKEN":"read-only"},get)["status"],"inventory_verified")
if __name__=="__main__":unittest.main()
