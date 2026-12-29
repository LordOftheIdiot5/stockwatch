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

class Slot:
    def __init__(self):self.objects={}
    def get_object(self,Bucket,Key):
        if Key not in self.objects:
            error=KeyError(Key)
            error.response={"ResponseMetadata":{"HTTPStatusCode":404}}
            raise error
        return {"Body":io.BytesIO(self.objects[Key])}
    def put_object(self,Bucket,Key,Body,ContentType):self.objects[Key]=Body

class NextDay(unittest.TestCase):
    groups={"OSL":{("NO0010096985","XOSL"):[ID]}}
    close=datetime(2026,12,1,18,tzinfo=timezone.utc)

    def stage(self):
        from unittest.mock import patch
        client=Slot()
        with patch("euronext_price_stage.completed_window",return_value=([Q],MARKETS)) as fetch:
            for dt in [self.close,self.close+timedelta(minutes=2)]:
                r=d.recover_display(client,self.groups,INV,dt)
                self.assertFalse(r["publicationAccepted"])
                self.assertEqual(r["currentDisplayRows"],0)
            fetch.assert_called_once()
        self.assertNotIn(d.KEY,client.objects)
        return client

    def test_verified_prior_day_only(self):
        client=self.stage()
        r=d.recover_display(client,self.groups,INV,NOW)
        self.assertTrue(r["displaySnapshotReadbackVerified"])
        row=json.loads(client.objects[d.KEY])["rows"][0]
        self.assertEqual(row["date"],"2026-12-01")
        self.assertFalse(row["officialClose"])
        self.assertEqual(d._pending_read(client),{})

    def test_expiry_and_changed_identity(self):
        from unittest.mock import patch
        for groups,now in [(self.groups,self.close+timedelta(days=1)),({},NOW)]:
            client=self.stage()
            with patch("euronext_price_stage.completed_window",return_value=([],[])):
                self.assertIsNone(d.recover_display(client,groups,INV,now))
            self.assertNotIn(d.KEY,client.objects)
            self.assertEqual(d._pending_read(client),{})

    def test_corruption_is_not_a_display(self):
        for change in (dict(listingId="wrong"),dict(currency="USD"),dict(officialClose=True),
                       dict(lastPublicationAt=self.close.isoformat()),dict(date="2026-11-30")):
            client=self.stage()
            doc=d._pending_read(client)
            doc["quotes"][0].update(change)
            d._pending_write(client,doc)
            with self.assertRaises(ValueError):d.recover_display(client,self.groups,INV,NOW)
            self.assertNotIn(d.KEY,client.objects)

    def test_evening_slot_and_morning_handoff(self):
        from unittest.mock import patch
        client=Slot()
        with patch("euronext_price_stage.completed_window",return_value=([Q],MARKETS)) as fetch:
            for stamp in (self.close,self.close+timedelta(minutes=30)):
                result=d.recover_display(client,self.groups,INV,stamp,stage_only=True)
                self.assertFalse(result["publicationAccepted"])
                self.assertTrue(result["pendingReadbackVerified"])
                self.assertEqual(result["pendingRows"],1)
            fetch.assert_called_once()
            self.assertNotIn(d.KEY,client.objects)
            self.assertEqual(d._pending_read(client)["acquired"],self.close.isoformat())
            result=d.recover_display(client,self.groups,INV,NOW.replace(hour=6,minute=35))
            self.assertTrue(result["displaySnapshotReadbackVerified"])
            self.assertEqual(d._pending_read(client),{})

    def test_evening_never_promotes_yesterdays_slot(self):
        from unittest.mock import patch
        client=self.stage()
        with patch("euronext_price_stage.completed_window",return_value=([],[])):
            self.assertIsNone(d.recover_display(client,self.groups,INV,NOW,stage_only=True))
        self.assertNotIn(d.KEY,client.objects)

    def test_evening_failed_readback(self):
        from unittest.mock import patch
        with patch("euronext_price_stage.completed_window",return_value=([Q],MARKETS)),patch.object(d,"_pending_read",return_value={}):
            with self.assertRaisesRegex(ValueError,"readback"):
                d.recover_display(Slot(),self.groups,INV,self.close,stage_only=True)

    def test_one_request_only_after_close(self):
        from unittest.mock import Mock,patch
        from euronext_price_stage import completed_window
        fetch=Mock(return_value=b"fixture")
        with patch("euronext_price_stage.stage",return_value=([Q],{})):
            self.assertEqual(completed_window(self.groups,NOW,fetch),([],[]))
            fetch.assert_not_called()
            rows,markets=completed_window(self.groups,self.close,fetch)
            self.assertEqual(rows,[Q])
            self.assertEqual(markets[0]["market"],"OSL")
            fetch.assert_called_once()
            self.assertTrue(fetch.call_args.args[0].endswith("/CURRENT_TRADING_DAY/OSL"))

if __name__=="__main__":unittest.main()
