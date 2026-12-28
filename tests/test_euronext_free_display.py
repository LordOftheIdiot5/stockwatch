import io,json,sys,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import euronext_free_display as d
NOW=datetime(2026,12,2,12,tzinfo=timezone.utc)
ID="ref:XOSL:EXAMPLE"
Q={"listingId":ID,"mic":"XOSL","currency":"NOK","date":"2026-12-01",
   "lastTradePrice":"10.2500","lastTradeAt":"2026-12-01T15:00:00+00:00",
   "lastPublicationAt":"2026-12-01T15:00:01+00:00","observedEligibleTrades":2,
   "classification":d.CLASSIFICATION,"officialClose":False,"publicPublicationAllowed":False,
   "historicalRetentionApproved":False}
MARKETS=[{"market":"OSL","sourceSha256":"a"*64,"eligibleListings":1}]
INV=[{"id":ID,"mic":"XOSL","priceDate":None}]
class Fake:
    def put_object(self,**kwargs):self.key=kwargs["Key"];self.raw=kwargs["Body"]
    def get_object(self,**kwargs):
        if kwargs["Key"]!=self.key:raise ValueError("wrong key")
        return {"Body":io.BytesIO(self.raw)}
class Current(unittest.TestCase):
    def oslo_batch(self, day="2026-12-23"):
        from oslo_source_identities_n59c import load, ROOT
        inventory=load(json.loads((ROOT/"data/listing-coverage-v1.json").read_text())["records"])
        rows=[r for r in inventory if r.get("sourceIdentity")]
        self.assertTrue(rows)
        quotes=[dict(Q,listingId=r["id"],mic=r["mic"],date=day,
                     lastTradeAt=day+"T15:00:00+00:00",lastPublicationAt=day+"T15:00:01+00:00")
                for r in rows]
        return quotes,[dict(MARKETS[0],eligibleListings=len(rows))],inventory

    def test_oslo_identity_review_requires_exact_closed_gap(self):
        now=datetime(2026,12,28,19,tzinfo=timezone.utc)
        quotes,markets,inventory=self.oslo_batch()
        with self.assertRaises(d.ExpiredDisplayCandidates) as hold:
            d.project(quotes,markets,inventory,now)
        dates=hold.exception.dates
        self.assertTrue(d.christmas_hold(dates,now))
        self.assertEqual(json.loads(json.dumps(dates)),["2026-12-23"]*len(quotes))
        self.assertFalse(d.christmas_hold(list(dates),now))
        self.assertFalse(d.christmas_hold(dates,now+timedelta(days=1)))
        self.assertFalse(d.christmas_hold(dates,now.replace(tzinfo=None)))
        self.assertFalse(d.christmas_hold(dates,now.replace(hour=23,minute=30)))

    def test_no_hold_for_old_mixed_missing_or_inconsistent_oslo_evidence(self):
        now=datetime(2026,12,28,19,tzinfo=timezone.utc)
        quotes,markets,inv=self.oslo_batch()
        old,_,_=self.oslo_batch("2026-12-22")
        for rows,meta in ((old,markets),(quotes[:-1]+old[-1:],markets),(quotes[:-1],markets),
                          (quotes[:-1],[dict(markets[0],eligibleListings=len(quotes)-1)]),
                          (quotes,[dict(markets[0],eligibleListings=0)])):
            with self.assertRaises(d.ExpiredDisplayCandidates) as hold:
                d.project(rows,meta,inv,now)
            self.assertFalse(d.christmas_hold(hold.exception.dates,now))
        for rows in ([],quotes+[quotes[0]],quotes[:-1]+[dict(quotes[-1],lastTradePrice="0")]):
            with self.assertRaises(ValueError) as invalid:
                d.project(rows,markets,inv,now)
            self.assertNotIsInstance(invalid.exception,d.ExpiredDisplayCandidates)

    def test_oslo_no_extension_of_display_age_or_ordinary_weekend(self):
        q,m,i=self.oslo_batch("2026-12-18")
        boundary=datetime(2026,12,20,15,tzinfo=timezone.utc)
        self.assertEqual(len(d.project(q,m,i,boundary)["rows"]),len(q))
        with self.assertRaises(d.ExpiredDisplayCandidates) as hold:
            d.project(q,m,i,boundary+timedelta(seconds=1))
        self.assertFalse(d.christmas_hold(hold.exception.dates,boundary+timedelta(days=1)))
    def test_project(self):
        r=d.project([Q],MARKETS,INV,NOW)
        self.assertEqual(len(r["rows"]),1)
        self.assertEqual(r["rows"][0]["price"],"10.2500")
        self.assertFalse(r["rows"][0]["officialClose"])
        self.assertNotIn("observedEligibleTrades",r["rows"][0])
    def test_exact_oslo_segments(self):
        for mic in ("MERK","XOAS"):
            q=dict(Q,mic=mic)
            r=d.project([q],MARKETS,[dict(INV[0],mic=mic)],NOW)
            self.assertEqual(r["rows"][0]["mic"],mic)
            with self.assertRaises(ValueError):d.project([q],MARKETS,INV,NOW)
    def test_currency_and_age(self):
        with self.assertRaises(ValueError):d.project([dict(Q,currency="EUR")],MARKETS,INV,NOW)
        with self.assertRaises(ValueError):d.project([Q],MARKETS,INV,NOW+timedelta(days=2))
    def test_publication_not_delayed(self):
        with self.assertRaises(ValueError):d.project([dict(Q,lastPublicationAt="2026-12-02T11:59:00+00:00")],MARKETS,INV,NOW)
    def test_duplicate(self):
        with self.assertRaises(ValueError):d.project([Q,Q],MARKETS,INV,NOW)
    def test_readback_and_fixed_key(self):
        c=Fake();s=d.project([Q],MARKETS,INV,NOW)
        result=d.publish_current(c,s)
        self.assertEqual(c.key,d.KEY)
        self.assertTrue(result["displaySnapshotReadbackVerified"])
        self.assertFalse(result["publicWebsiteReadbackVerified"])
        self.assertEqual(json.loads(c.raw),s)
    def test_policy_scope(self):
        p=json.loads((Path(__file__).resolve().parents[1]/"scripts/euronext-free-display-policy.json").read_text())
        env={"GITHUB_REF":"refs/heads/main","GITHUB_EVENT_NAME":"schedule"}
        self.assertTrue(d.approved(p,env))
        with self.assertRaises(ValueError):d.approved(dict(p,commercialBenefit=True),env)
        with self.assertRaises(ValueError):d.approved(p,dict(env,GITHUB_EVENT_NAME="pull_request"))
        with self.assertRaises(ValueError):d.approved(p,dict(env,STOCKWATCH_EURONEXT_FREE_DISPLAY_DISABLED="true"))
if __name__=="__main__":unittest.main()
