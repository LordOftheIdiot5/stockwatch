import sys,unittest
from datetime import datetime,timezone,date
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from lseg_current_n75 import snapshot,publish
NOW=datetime(2026,12,4,20,tzinfo=timezone.utc)
TARGET={"GB0007980591":"ref:XLON:BP/"}
ROW={"listingId":"ref:XLON:BP/","isin":"GB0007980591","mic":"XLON","currency":"GBP","price":"4.1234","date":"2026-12-04","tradeTime":"2026-12-04T16:29:00+00:00","publicationTime":"2026-12-04T16:30:01+00:00","kind":"observed_xlon_sampled_last_trade","officialClose":False}
class Test(unittest.TestCase):
 def test_shape(self):
    doc=snapshot([ROW],TARGET,date(2026,12,4),NOW,13);self.assertEqual(doc["rows"],[ROW]);self.assertEqual(doc["scope"],"free_informational_current_display")
 def test_scope_and_duplicates(self):
    for rows in ([ROW,ROW],[dict(ROW,currency="GBX")],[dict(ROW,officialClose=True)],[dict(ROW,isin="GB0009895292")],[dict(ROW,publicationTime=NOW.isoformat())]):
        with self.assertRaises(ValueError):snapshot(rows,TARGET,date(2026,12,4),NOW,13)
 def test_no_pr_publish(self):
    with self.assertRaises(ValueError):publish({},{"GITHUB_REF":"refs/pull/369/merge","GITHUB_EVENT_NAME":"pull_request"})

class Readback(unittest.TestCase):
 def test_hold_requires_real_session_and_same_job(self):
    from datetime import timedelta
    from lseg_eligible_trade_n75 import hold_receipt
    from lseg_public_readback_n75 import validated_hold
    env=dict(GITHUB_RUN_ID="422",GITHUB_RUN_ATTEMPT="1",GITHUB_REF="refs/heads/main",GITHUB_EVENT_NAME="schedule")
    now=datetime(2026,12,29,15,14,tzinfo=timezone.utc)
    self.assertIsNone(validated_hold(env,now))
    proof=hold_receipt(env,now,date(2026,12,24))
    env.update(N75_LONDON_HOLD=proof)
    result=validated_hold(env,now+timedelta(seconds=2))
    self.assertFalse(result["publicWebsiteReadback"] or result["publicPublication"] or result["publicationAccepted"])
    for change in (dict(GITHUB_RUN_ID="423"),dict(GITHUB_RUN_ATTEMPT="2"),dict(GITHUB_EVENT_NAME="pull_request"),
                   dict(N75_LONDON_HOLD="bad"),dict(N75_LONDON_HOLD=proof[:-2]+"23")):
        with self.assertRaises(ValueError):
            validated_hold(env|change,now)
    for dt in (-1,601):
        with self.assertRaises(ValueError):
            validated_hold(env,now+timedelta(seconds=dt))
    with self.assertRaises(ValueError):
        hold_receipt(env,NOW,NOW.date())
    late=now.replace(hour=16,minute=39)
    env.update(N75_LONDON_HOLD=hold_receipt(env,late,date(2026,12,24)))
    with self.assertRaises(ValueError):
        validated_hold(env,late+timedelta(minutes=3))

 def test_receipt_written_only_for_held_publication(self):
    import os,sys,tempfile
    from unittest.mock import patch
    import lseg_eligible_trade_n75 as collector
    from lseg_public_readback_n75 import validated_hold
    now=datetime(2026,12,29,15,14,tzinfo=timezone.utc)
    with tempfile.TemporaryDirectory() as directory:
        path=Path(directory)/"env"
        env=dict(GITHUB_ENV=str(path),GITHUB_RUN_ID="100",GITHUB_RUN_ATTEMPT="1",
                 GITHUB_REF="refs/heads/main",GITHUB_EVENT_NAME="schedule")
        class Clock(datetime):
            @classmethod
            def now(cls,tz):return now
        with patch.dict(os.environ,env),patch.object(collector,"datetime",Clock),patch.object(collector,"run",return_value=date(2026,12,24)):
            with patch.object(sys,"argv",["collector"]):collector.main()
            self.assertFalse(path.exists())
            with patch.object(sys,"argv",["collector","--publish-current"]):collector.main()
        name,proof=path.read_text().strip().split("=")
        self.assertEqual(validated_hold(env|{name:proof},now)["session"],"2026-12-24")

 def test_without_receipt_cannot_skip_missing_london(self):
    import lseg_public_readback_n75 as m
    from unittest.mock import patch
    with patch.object(m,"fetch",return_value='{"schemaVersion":2,"cohort":"expanded-research","universe":6,"covered":0,"remaining":6,"sourceCounts":[]}'):
        with self.assertRaisesRegex(ValueError,"London coverage missing"):m.verify()

if __name__=="__main__":unittest.main()
