import sys,unittest,json
from datetime import date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from euronext_daily_receipt import candidates_for_queue,internal_daily_policy,retain_internal
from euronext_price_stage import stage_failure
class DailyReceipt(unittest.TestCase):
    def test_sanitized_stage_failure(self):
        self.assertEqual(stage_failure(ValueError("no eligible current display observations"),"display"),{"stage":"display","market":None,"type":"ValueError","reason":"no eligible current display observations"})
        self.assertEqual(stage_failure(ValueError("secret signed URL"),"download","OSL"),{"stage":"download","market":"OSL","type":"ValueError","reason":"unclassified"})
        self.assertEqual(stage_failure(KeyError("private token"),"parse","unexpected")["market"],None)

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
    def test_scoped_internal_policy_and_storage(self):
        policy=json.loads((Path(__file__).resolve().parents[1]/"scripts/euronext-internal-daily-policy.json").read_text())
        env={"GITHUB_REF":"refs/heads/main","GITHUB_EVENT_NAME":"schedule","STOCKWATCH_R2_BUCKET":"stockwatch-private-market-history","STOCKWATCH_R2_ACCOUNT_ID":"a"*32,"STOCKWATCH_R2_ACCESS_KEY_ID":"fixture","STOCKWATCH_R2_SECRET_ACCESS_KEY":"fixture"}
        self.assertEqual(internal_daily_policy(policy,env),"a"*32)
        for k in ("rawFileRetention","publicPriceDisplay","paidAnalyticsDistribution","commercialExport"):
            with self.assertRaises(ValueError):internal_daily_policy({**policy,k:True},env)
        for changes in ({"GITHUB_REF":"refs/heads/feature"},{"GITHUB_EVENT_NAME":"pull_request"},{"STOCKWATCH_R2_BUCKET":"public"},{"STOCKWATCH_EURONEXT_INTERNAL_DAILY_DISABLED":"true"}):
            with self.assertRaises(ValueError):internal_daily_policy(policy,{**env,**changes})
        from private_r2_archive import configuration
        with self.assertRaises(ValueError):configuration(env)
    def test_daily_storage_does_not_accept_duplicate_listings(self):
        with self.assertRaises(ValueError):
            retain_internal(None,[{"listingId":"x"},{"listingId":"x"}],[])
if __name__=="__main__":unittest.main()

class WeeklyRenewal(unittest.TestCase):
    """The Monday renewal must not publish the free display (48 h trade-age rule)."""
    def test_monday_run_cannot_display_friday_trades(self):
        from datetime import datetime,timezone
        import euronext_free_display as d
        q={"listingId":"ref:XOSL:EXAMPLE","mic":"XOSL","currency":"NOK","date":"2026-12-11",
           "lastTradePrice":"10.25","lastTradeAt":"2026-12-11T15:25:00+00:00",
           "lastPublicationAt":"2026-12-11T15:25:01+00:00","observedEligibleTrades":1,
           "classification":d.CLASSIFICATION,"officialClose":False,"publicPublicationAllowed":False,
           "historicalRetentionApproved":False}
        markets=[{"market":"OSL","sourceSha256":"a"*64,"eligibleListings":1}]
        inv=[{"id":q["listingId"],"mic":"XOSL","priceDate":None}]
        with self.assertRaisesRegex(ValueError,"no eligible current display observations"):
            d.project([q],markets,inv,datetime(2026,12,14,3,40,tzinfo=timezone.utc))
    def test_renewal_workflow_retains_without_display(self):
        wf=(Path(__file__).resolve().parents[1]/".github/workflows/euronext-reference-renewal.yml").read_text(encoding="utf-8")
        self.assertIn("cron: '40 3 * * 1'",wf)
        self.assertIn("euronext_daily_receipt.py --retain-internal-daily",wf)
        self.assertNotIn("--publish-free-current",wf)

class ChristmasHold(unittest.TestCase):
    def test_expired_valid_batch_holds_without_storage_write(self):
        from datetime import datetime,timezone
        from unittest.mock import Mock
        import euronext_free_display as d
        from euronext_daily_receipt import display_current_or_holiday_hold
        q={"listingId":"ref:XOSL:EXAMPLE","mic":"XOSL","currency":"NOK","date":"2026-12-23",
           "lastTradePrice":"10.25","lastTradeAt":"2026-12-23T15:25:00+00:00",
           "lastPublicationAt":"2026-12-23T15:25:01+00:00","observedEligibleTrades":1,
           "classification":d.CLASSIFICATION,"officialClose":False,"publicPublicationAllowed":False,
           "historicalRetentionApproved":False}
        markets=[{"market":"OSL","sourceSha256":"a"*64,"eligibleListings":1}]
        inv=[{"id":q["listingId"],"mic":"XOSL","priceDate":None}]
        now=datetime(2026,12,26,13,tzinfo=timezone.utc)
        client=Mock()
        hold=display_current_or_holiday_hold(client,[q],markets,inv,now)
        self.assertEqual(hold["displayStatus"],"holiday_expired_no_publication")
        self.assertFalse(hold["publicationAccepted"])
        client.put_object.assert_not_called()
        for bad,when in (([],now),([q],datetime(2026,12,28,13,tzinfo=timezone.utc)),([dict(q,lastTradePrice="0")],now)):
            with self.assertRaises(ValueError):display_current_or_holiday_hold(client,bad,markets,inv,when)
        client.put_object.assert_not_called()

class DailyDiagnostics(unittest.TestCase):
    def test_closed_observations_and_late_open_sessions_never_write(self):
        import euronext_daily_receipt as m
        from unittest.mock import Mock,patch
        from datetime import datetime,timezone
        import euronext_free_display as display
        client=Mock()
        now=datetime(2026,12,26,13,tzinfo=timezone.utc)
        for mic,day in (("XOSL","2026-12-24"),("XPAR","2026-12-25"),("XMIL","2027-01-01")):
            with self.assertRaisesRegex(ValueError,"closed source session"):
                m.check_dates([{"mic":mic,"date":day}])
        with patch.object(display,"project",side_effect=display.ExpiredDisplayCandidates(["2026-12-23"])):
            with self.assertRaises(display.ExpiredDisplayCandidates):
                m.display_current_or_holiday_hold(client,[{"mic":"XPAR","date":"2026-12-23"}],[],[],now)
        client.put_object.assert_not_called()

    def test_full_oslo_identity_hold_never_authorises_live_display(self):
        from unittest.mock import Mock
        import euronext_daily_receipt as receipt
        import euronext_free_display as display
        from datetime import datetime,timezone
        now=datetime(2026,12,28,19,tzinfo=timezone.utc)
        client=Mock()
        quotes=[{"listingId":"example","mic":"XOSL","currency":"NOK","date":"2026-12-23",
                 "lastTradeAt":"2026-12-23T15:00:00+00:00","lastPublicationAt":"2026-12-23T15:00:01+00:00",
                 "classification":display.CLASSIFICATION,"lastTradePrice":"1","observedEligibleTrades":1,
                 "officialClose":False,"publicPublicationAllowed":False,"historicalRetentionApproved":False}]
        markets=[{"market":"OSL","sourceSha256":"a"*64,"eligibleListings":1}]
        inv=[{"id":"example","mic":"XOSL","sourceIdentity":"reviewed"}]
        with self.assertRaises(display.ExpiredDisplayCandidates) as caught:
            receipt.display_current_or_holiday_hold(client,quotes,markets,inv,now)
        self.assertTrue(display.christmas_hold(caught.exception.dates,now))
        client.put_object.assert_not_called()
    def test_failure_stages_without_private_details(self):
        import euronext_daily_receipt as m
        import io
        from unittest.mock import Mock,patch
        from contextlib import redirect_stdout
        def fail(*args):raise ValueError("private-fixture")
        for expected in ("acquisition","source_sessions","private_storage","observations"):
            store=Mock(side_effect=fail)
            def inspect(*args,retain,**kwargs):
                if expected=="acquisition":fail()
                if expected=="observations":return {"ephemeralDatedObservations":0}
                day="2026-12-24" if expected=="source_sessions" else "2026-12-23"
                retain([{"mic":"XOSL","date":day}],[])
            def daily(stage):
                m.process({},[],store,None,[],False,stage)
            output=io.StringIO()
            with patch.object(m,"inspect",side_effect=inspect),patch.object(m,"daily",side_effect=daily), \
                    redirect_stdout(output),self.assertRaises(SystemExit) as failure:
                m.main()
            self.assertEqual(failure.exception.code,1)
            self.assertIn('"stage": "'+expected+'"',output.getvalue())
            self.assertNotIn("private-fixture",output.getvalue())
            self.assertEqual(store.call_count,int(expected=="private_storage"))


    def test_expired_display_has_safe_failure_reason(self):
        import io
        from unittest.mock import patch
        from contextlib import redirect_stdout
        import euronext_daily_receipt as receipt
        from euronext_free_display import ExpiredDisplayCandidates
        def fail(stage):
            stage("display_validation")
            raise ExpiredDisplayCandidates(["private fixture"])
        output = io.StringIO()
        with patch.object(receipt, "daily", fail), redirect_stdout(output), self.assertRaises(SystemExit) as err:
            receipt.main()
        self.assertEqual(err.exception.code, 1)
        self.assertIn("all eligible trades expired", output.getvalue())
        self.assertNotIn("private fixture", output.getvalue())


class EveningSchedule(unittest.TestCase):
    def test_schedule_scope(self):
        from datetime import datetime,timezone
        from euronext_daily_receipt import evening_session
        env={"GITHUB_REF":"refs/heads/main","GITHUB_EVENT_NAME":"schedule","EURONEXT_CRON":"37 18 * * 1-5"}
        now=datetime(2026,12,29,18,37,tzinfo=timezone.utc)
        self.assertTrue(evening_session(env,now))
        self.assertTrue(evening_session(env,now.replace(hour=19)))
        for key,bad in (("GITHUB_REF","refs/heads/test"),("GITHUB_EVENT_NAME","workflow_dispatch"),
                        ("GITHUB_EVENT_NAME","push"),("EURONEXT_CRON","35 6 * * 2-6"),
                        ("EURONEXT_CRON","")):
            with self.assertRaises(ValueError):evening_session({**env,key:bad},now)
        for dt in (now.replace(day=25),now.replace(day=26),now.replace(minute=36),now.replace(hour=22)):
            self.assertFalse(evening_session(env,dt))
        wf=(Path(__file__).resolve().parents[1]/".github/workflows/euronext-price-stage.yml").read_text()
        self.assertEqual(wf.count("cron: '37 18 * * 1-5'"),1)
        self.assertEqual(wf.count("cron: '35 6 * * 2-6'"),1)
        self.assertIn("EURONEXT_CRON: ${{ github.event.schedule }}",wf)
        self.assertEqual(wf.count("--evening-check"),1)
        self.assertIn('[ "$EURONEXT_CRON" != "35 6 * * 2-6" ]',wf)

    def test_evening_no_archive_or_publication(self):
        from datetime import datetime,timezone
        from unittest.mock import patch,Mock
        import euronext_daily_receipt as m
        import euronext_free_display as d
        now=datetime(2026,12,29,19,tzinfo=timezone.utc)
        def inspect(*args,display,retain=None,latest_only=False):
            self.assertIsNone(retain)
            self.assertTrue(latest_only)
            return display([],[])
        with patch.object(m,"inspect",side_effect=inspect),patch.object(m,"joined",return_value=({},0,0)),patch.object(d,"project") as normal,patch.object(d,"recover_display") as recover:
            client=Mock()
            run=lambda:m.evening_check({},[],client,[],now)
            self.assertFalse(run()["publicationAccepted"])
            normal.side_effect=ValueError("identity conflict")
            with self.assertRaises(ValueError):run()
            recover.assert_not_called()
            normal.side_effect=d.ExpiredDisplayCandidates(["2026-12-23"])
            recover.return_value=None
            with self.assertRaises(d.ExpiredDisplayCandidates):run()
            recover.return_value={"publicationAccepted":False,"currentDisplayRows":0}
            self.assertFalse(run()["publicationAccepted"])
            recover.assert_called_with(client,{},[],now,stage_only=True)
            self.assertEqual(client.mock_calls,[])

class LimitedFallback(unittest.TestCase):
    def test_only_expiry_allows_alternative(self):
        from unittest.mock import patch
        import euronext_daily_receipt as m
        from euronext_free_display import ExpiredDisplayCandidates
        def inspect(*args,display,**kwargs):
            display([],[])
            return {"ephemeralDatedObservations":1}
        with patch.object(m,"inspect",side_effect=inspect),patch.object(m,"joined",return_value=({},0,0)),patch.object(m,"display_current_or_holiday_hold") as normal,patch("euronext_free_display.recover_display") as recovery:
            normal.side_effect=ValueError("identity conflict")
            with self.assertRaises(ValueError):
                m.process({},[],object(),None,[],True,lambda _:None)
            recovery.assert_not_called()
            normal.side_effect=ExpiredDisplayCandidates(["2026-12-23"])
            recovery.return_value=None
            with self.assertRaises(ExpiredDisplayCandidates):
                m.process({},[],object(),None,[],True,lambda _:None)
            recovery.assert_called_once()
            recovery.return_value={"publicationAccepted":False,"currentDisplayRows":0}
            m.process({},[],object(),None,[],True,lambda _:None)
