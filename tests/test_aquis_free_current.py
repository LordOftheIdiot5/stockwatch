import sys,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import aquis_free_current as a
NOW=datetime(2026,12,2,12,tzinfo=timezone.utc)
ID="ref:XHEL:EX"
ROW={"listingId":ID,"isin":"FI0009000681","mic":"XHEL","currency":"EUR","executionMic":"AQEU","kind":"alternate_venue_last_continuous_trade","price":"4.50000","date":"2026-12-01","tradeTime":"2026-12-01T15:00:00+00:00","publicationTime":"2026-12-01T15:00:01+00:00"}
class Free(unittest.TestCase):
 def test_nordic_january_trades_follow_each_listing_calendar(self):
  # The OTH partition can contain both open and closed venues on one date.
  for mic in ("XOSL","XCSE","XSTO","XHEL"):
   ident=f"ref:{mic}:EX"
   for day in (1,4,6,7):
    with self.subTest(mic=mic,day=day):
     stamp=f"2027-01-{day:02d}"
     row=dict(ROW,listingId=ident,mic=mic,currency=a.CCY[mic],date=stamp,
              tradeTime=stamp+"T12:00:00+00:00",publicationTime=stamp+"T12:00:01+00:00")
     now=datetime(2027,1,day+1,10,tzinfo=timezone.utc)
     known={ident:{"mic":mic}}
     if day==1 or (day==6 and mic in {"XSTO","XHEL"}):
      with self.assertRaisesRegex(ValueError,"closed session"):
       a.project([row],known,now)
     else:
      doc=a.project([row],known,now)
      self.assertEqual(doc["rows"][0]["listingId"],ident)
      self.assertFalse(doc["rows"][0]["officialClose"])
 def test_scope(self):
  d=a.project([ROW],{ID:{"mic":"XHEL"}},NOW)
  self.assertEqual(d["rows"][0]["price"],"4.50000")
  self.assertFalse(d["rows"][0]["officialClose"])
  self.assertEqual(d["scope"],a.SCOPE)
 def test_expiry_duplicate_and_identity(self):
  for rows,now in [([ROW],NOW+timedelta(days=2)),([ROW,ROW],NOW),([dict(ROW,currency="SEK")],NOW),([dict(ROW,executionMic="AQEA")],NOW)]:
   with self.assertRaises(ValueError):a.project(rows,{ID:{"mic":"XHEL"}},now)
 def test_expired_review_is_distinct_from_invalid_source(self):
  monday=NOW+timedelta(days=5)
  with self.assertRaises(a.ExpiredCandidates) as exc:a.project([ROW],{ID:{"mic":"XHEL"}},monday)
  self.assertEqual(exc.exception.count,1)
  self.assertEqual(exc.exception.dates,["2026-12-01"])
  for bad in (dict(ROW,price="0"),dict(ROW,publicationTime="2026-12-01T14:00:00+00:00")):
   with self.assertRaises(ValueError) as failure:a.project([bad],{ID:{"mic":"XHEL"}},monday)
   self.assertNotIsInstance(failure.exception,a.ExpiredCandidates)
  with self.assertRaises(ValueError) as failure:a.project([],{ID:{"mic":"XHEL"}},monday)
  self.assertNotIsInstance(failure.exception,a.ExpiredCandidates)
 def test_nordic_holiday_is_narrow_and_never_accepts_corrupt_source(self):
  from unittest.mock import patch
  known={ID:{"mic":"XHEL"}}
  mapping={("FI0009000681","EUR"):{"listingId":ID,"mic":"XHEL"}}
  now=datetime(2026,12,25,12,tzinfo=timezone.utc)
  summary={"tradeDate":"2026-12-24","candidateListings":0,"verifiedTradeReferences":1,"madridHolidayWitnesses":1}
  with patch.object(a,"native_daily_candidates",return_value=([],summary)):
   with self.assertRaises(a.NordicHolidayHold):a.collect_splits(mapping,known,now,lambda url:b"data")
   with self.assertRaisesRegex(ValueError,"Nordic source has no candidates"):
    a.collect_splits(mapping,known,now+timedelta(days=3),lambda url:b"data")
  for bad in (dict(summary,tradeDate="2026-12-23"),dict(summary,invalidTimestamps=1),
              dict(summary,verifiedTradeReferences=0),dict(summary,blockedSecurityIds=1),dict(summary,invalidReferences=1)):
   with patch.object(a,"native_daily_candidates",return_value=([],bad)):
    with self.assertRaisesRegex(ValueError,"Nordic source has no candidates"):
     a.collect_splits(mapping,known,now,lambda url:b"data")
 def test_no_pr_write(self):
  with self.assertRaises(ValueError):a.publish({},{"GITHUB_REF":"refs/pull/1/merge","GITHUB_EVENT_NAME":"pull_request"})
 def test_closed_market_requires_positive_oth_evidence(self):
  now=datetime(2026,12,25,12,tzinfo=timezone.utc)
  mapping={("FI0009000681","EUR"):{"listingId":ID,"mic":"XHEL"}}
  definition='{{"msgType_":8},"security_":{"securityId_":7,"isin_":"ES0144580Y14","currency_":"EUR","mic_":"XMAD","testStock_":0,"isPricedAsRate_":0,"tradeable_":1}}'
  trade='{{"msgType_":5},"securityId_":7,"tradeRef_":1,"price_":4.50000,"quantity_":100,"tradeType_":1,"mic_":"AQEU","timestamp_":20261224T10:00:00+00:00,"pubTimestamp_":20261224T10:00:01+00:00}'
  def run(*rows):
   a.collect_splits(mapping,{ID:{"mic":"XHEL"}},now,lambda url:"\n".join(rows).encode())
  with self.assertRaises(a.NordicHolidayHold):run(definition,trade)
  for rows in [(definition.replace("XMAD","bad"),trade),(definition.replace("EUR","ZZZ"),trade),
               (definition,trade,trade.replace('"tradeType_":1','"tradeType_":0')),
               (definition,trade.replace("T10","T13")),(definition,trade,trade.replace('":7,','":8,'))]:
   with self.assertRaisesRegex(ValueError,"Nordic source has no candidates"):run(*rows)

 def test_optional_eu_splits(self):
  from unittest.mock import patch
  germany=dict(ROW,listingId="D",mic="XETR",isin="DE0005190003",currency="EUR")
  known={ID:{"mic":"XHEL"}, "D":{"mic":"XETR"}}
  mapping={("FI0009000681","EUR"):{"listingId":ID,"mic":"XHEL"},("DE0005190003","EUR"):{"listingId":"D","mic":"XETR"}}
  with patch.object(a,"native_daily_candidates",side_effect=[([ROW],{"tradeDate":"2026-12-01"}),([germany],{"tradeDate":"2026-12-01"})]):
   rows,stats=a.collect_splits(mapping,known,NOW,lambda url:b"data")
   self.assertEqual(len(rows),2)
   self.assertEqual(stats["XET"]["rows"],1)
  with patch.object(a,"native_daily_candidates",side_effect=[([ROW],{"tradeDate":"2026-12-01"}),([germany],{"tradeDate":"2026-11-30"})]):
   rows,stats=a.collect_splits(mapping,known,NOW,lambda url:b"data")
   self.assertEqual(len(rows),1)
   self.assertEqual(stats["XET"]["status"],"unavailable")
  def failed(url):
   if url!=a.EU_FILES["OTH"]:raise OSError("source unavailable")
   return b"data"
  with patch.object(a,"native_daily_candidates",return_value=([ROW],{"tradeDate":"2026-12-01"})):
   rows,stats=a.collect_splits(mapping,known,NOW,failed)
   self.assertEqual(len(rows),1)
   self.assertEqual(stats["XET"]["status"],"unavailable")
class SplitRecovery(unittest.TestCase):
 def setUp(self):
  self.ids={"OTH":("FI0009000681","XHEL"),"ENXT":("FR0000120271","XPAR"),"XET":("DE0005190003","XETR")}
  self.mapping={(isin,"EUR"):{"listingId":s,"isin":isin,"mic":mic,"currency":"EUR"} for s,(isin,mic) in self.ids.items()}
  self.known={s:{"mic":mic} for s,(_,mic) in self.ids.items()}
  self.files={a.EU_FILES[s]:('{{"msgType_":8},"security_":{"securityId_":7,"isin_":"%s","currency_":"EUR","mic_":"%s","testStock_":0,"isPricedAsRate_":0,"tradeable_":1}}'%(isin,mic)).encode() for s,(isin,mic) in self.ids.items()}
  self.trade=b'\n{{"msgType_":5},"securityId_":7,"tradeRef_":1,"price_":4.50000,"quantity_":100,"tradeType_":1,"mic_":"AQEU","timestamp_":20261201T15:00:00.123456+00:00,"pubTimestamp_":20261201T15:00:01.123456+00:00}'

 def run_split(self):
  return a.collect_splits(self.mapping,self.known,NOW,self.files.__getitem__)

 def test_all_empty_no_date(self):
  with self.assertRaises(a.NoTradeEvidence) as err:self.run_split()
  self.assertEqual(set(err.exception.stats),set(self.ids))
  for s in err.exception.stats.values():
   self.assertEqual(s["status"],"definitions_only")
   self.assertNotIn("tradeDate",s)

 def test_other_files_anchor_only_their_own_rows(self):
  self.files[a.EU_FILES["XET"]]+=self.trade
  rows,stats=self.run_split()
  self.assertEqual([r["listingId"] for r in rows],["XET"])
  self.assertNotIn("tradeDate",stats["OTH"])
  self.files[a.EU_FILES["ENXT"]]+=self.trade
  rows,stats=self.run_split()
  self.assertEqual({r["listingId"] for r in rows},{"ENXT","XET"})
  self.assertTrue(all(not row["officialClose"] for row in a.project(rows,self.known,NOW)["rows"]))
  with self.assertRaises(a.ExpiredCandidates):a.project(rows,self.known,NOW+timedelta(days=2))
  self.files[a.EU_FILES["OTH"]]+=self.trade
  rows,stats=self.run_split()
  self.assertEqual(len(rows),3)

 def test_conflicting_dates_do_not_pick_first_without_anchor(self):
  self.files[a.EU_FILES["XET"]]+=self.trade.replace(b"20261201",b"20261130")
  self.files[a.EU_FILES["ENXT"]]+=self.trade
  with self.assertRaisesRegex(ValueError,"split session"):self.run_split()

 def test_malformed_or_failed_files_are_not_empty(self):
  self.files[a.EU_FILES["XET"]]+=self.trade
  for s in ("OTH","ENXT"):
   url=a.EU_FILES[s]
   good=self.files[url]
   for bad in (b"",b"bad",good+b"\nmalformed",good+self.trade.replace(b"20261201",b"20261301")):
    self.files[url]=bad
    with self.assertRaises(ValueError) as err:self.run_split()
    self.assertNotIsInstance(err.exception,a.NoTradeEvidence)
   self.files[url]=good
   def fail(u):
    if u==url:raise OSError("unavailable")
    return self.files[u]
   with self.assertRaises(OSError):a.collect_splits(self.mapping,self.known,NOW,fail)

 def test_missing_issuer_mapping_is_not_a_candidate(self):
  self.files[a.EU_FILES["XET"]]+=self.trade
  self.files[a.EU_FILES["XET"]]=self.files[a.EU_FILES["XET"]].replace(b"DE0005190003",b"FR0000120271")
  with self.assertRaisesRegex(ValueError,"no verified split candidates"):self.run_split()

 def test_closed_optional_venue_and_weekends(self):
  for day in ("24","25","26","27","31"):
   stamp="2026-12-"+day
   row=dict(ROW,listingId="XET",mic="XETR",isin="DE0005190003",date=stamp,
            tradeTime=stamp+"T11:00:00+00:00",publicationTime=stamp+"T11:01:00+00:00")
   with self.assertRaisesRegex(ValueError,"closed session"):
    a.project([row],self.known,datetime.fromisoformat(stamp+"T15:00:00+00:00")+timedelta(days=1))


class FakeError(Exception):
 def __init__(self,status,code):
  self.response={"ResponseMetadata":{"HTTPStatusCode":status},"Error":{"Code":code}}


class SnapshotGuard(unittest.TestCase):
 def setUp(self):
  from unittest.mock import Mock,patch
  self.client=Mock()
  boto=Mock()
  boto.client.return_value=self.client
  self.enterContext(patch.dict(sys.modules,{"boto3":boto,"botocore.config":Mock(),
      "botocore.exceptions":Mock(ClientError=FakeError)}))
  self.enterContext(patch.object(a,"configuration",return_value="fixture"))
  self.env=dict(GITHUB_REF="refs/heads/main",GITHUB_EVENT_NAME="schedule",
                STOCKWATCH_R2_ACCESS_KEY_ID="unused",STOCKWATCH_R2_SECRET_ACCESS_KEY="unused")
  self.old=self.snapshot()
  self.new=self.snapshot(at=NOW+timedelta(minutes=1),**self.later_trade())
  self.tag='"'+"a"*32+'"'

 def later_trade(self):
  return dict(tradeTime="2026-12-01T15:10:00+00:00",publicationTime="2026-12-01T15:10:01+00:00",price="5.00000")

 def snapshot(self,at=NOW,extra=False,**changes):
  rows=[dict(ROW,**changes)]
  if extra:rows.append(dict(ROW,listingId="D",mic="XETR",isin="DE0005190003"))
  return a.project(rows,{r["listingId"]:{"mic":r["mic"]} for r in rows},at)

 def stored(self,doc=None,raw=None,**meta):
  from io import BytesIO
  if raw is None:raw=a.json.dumps(doc if doc is not None else self.old).encode()
  return dict({"Body":BytesIO(raw),"ContentLength":len(raw),"LastModified":NOW,"ETag":self.tag},**meta)

 def write(self,prior,new,partial=False,readback=None):
  fresh=self.stored(raw=readback if readback is not None else a.json.dumps(new,separators=(",",":"),sort_keys=True).encode())
  self.client.get_object.side_effect=[prior,fresh]
  return a.publish(new,self.env,partial=partial)

 def test_creation_requires_exact_missing_key_and_conditional_put(self):
  for partial in (False,True):
   self.client.reset_mock()
   self.assertTrue(self.write(FakeError(404,"NoSuchKey"),self.new,partial))
   self.client.put_object.assert_called_once()
   args=self.client.put_object.call_args.kwargs
   self.assertEqual(args["IfNoneMatch"],"*")
   self.assertNotIn("IfMatch",args)
   self.assertEqual(self.client.get_object.call_count,2)

 def test_no_creation_on_denial_unknown_key_or_network_error(self):
  for partial in (False,True):
   for failure in (FakeError(403,"NoSuchKey"),FakeError(404,"NoSuchBucket"),FakeError(404,"404"),
                   PermissionError(),TimeoutError()):
    with self.assertRaises(type(failure)):self.write(failure,self.new,partial)
  self.client.put_object.assert_not_called()

 def test_newer_trade_replaces_on_exact_version_only(self):
  prior=self.stored()
  self.assertTrue(self.write(prior,self.new))
  self.assertTrue(prior["Body"].closed)
  self.client.put_object.assert_called_once()
  args=self.client.put_object.call_args.kwargs
  self.assertEqual(args["IfMatch"],self.tag)
  self.assertNotIn("IfNoneMatch",args)
  self.assertEqual(a.json.loads(args["Body"]),self.new)
  self.assertEqual(self.client.get_object.call_count,2)

 def test_full_does_not_replace_newer_richer_or_conflicting_evidence(self):
  after=NOW+timedelta(minutes=2)
  for prior,new in ((self.new,self.snapshot(at=after)),
                    (self.old,self.snapshot(at=after,price="5")),
                    (self.old,self.snapshot(at=after,isin="DE0005190003")),
                    (self.old,self.snapshot(at=after,publicationTime="2026-12-01T15:20:00+00:00")),
                    (self.snapshot(extra=True),self.new),
                    (self.old,self.snapshot(at=after,**self.later_trade()) | {"checkedAt":NOW.isoformat()})):
   with self.subTest(prior=prior["checkedAt"]):
    self.assertFalse(self.write(self.stored(prior,LastModified=datetime.fromisoformat(prior["checkedAt"])),new))
  self.client.put_object.assert_not_called()

 def test_full_older_day_with_no_shared_keys_is_held(self):
  yesterday=self.snapshot(at=NOW+timedelta(minutes=1),listingId="D",mic="XETR",isin="DE0005190003",
      date="2026-11-30",tradeTime="2026-11-30T15:00:00+00:00",publicationTime="2026-11-30T15:00:01+00:00")
  self.assertFalse(self.write(self.stored(),yesterday))
  self.client.put_object.assert_not_called()

 def test_partial_preserves_recent_snapshot_and_conflicts_when_old(self):
  for delta in (timedelta(minutes=1),timedelta(hours=24),timedelta(hours=24,seconds=1)):
   self.assertFalse(self.write(self.stored(),self.snapshot(at=NOW+delta,**self.later_trade()),True))
  at=NOW+timedelta(hours=25)
  self.assertFalse(self.write(self.stored(),self.snapshot(at=at,price="5"),True))
  self.client.put_object.assert_not_called()
  self.assertTrue(self.write(self.stored(),self.snapshot(at=at,**self.later_trade()),True))
  self.assertEqual(self.client.put_object.call_args.kwargs["IfMatch"],self.tag)

 def test_invalid_storage_state_cannot_be_overwritten(self):
  for partial in (False,True):
   for prior in (self.stored(ETag="*"),self.stored(ETag=None),self.stored(ContentLength=3),
                 self.stored(LastModified=None),self.stored(LastModified=NOW+timedelta(hours=1)),
                 self.stored(LastModified=NOW-timedelta(hours=1)),self.stored(raw=b"{}"),
                 self.stored(raw=b"!"*(a.MAX_BYTES+1)),self.stored(raw=b'{"a":1,"a":2}'),
                 self.stored(raw=b"bad"),self.stored(dict(self.old,scope="archive")),
                 self.stored(dict(self.old,checkedAt="bad")),self.stored(dict(self.old,rows=[])),
                 self.stored(dict(self.old,rows=self.old["rows"]*2)),
                 self.stored(dict(self.old,rows=self.old["rows"]+[dict(self.old["rows"][0],listingId="z")]))):
    with self.assertRaises(ValueError):self.write(prior,self.new,partial)
  self.client.put_object.assert_not_called()

 def test_existing_and_incoming_must_obey_all_display_checks(self):
  for changes in (dict(currency="NOK"),dict(officialClose=0),dict(executionMic="XHEL"),
                  dict(kind="close"),dict(isin="bad"),dict(price="0"),dict(date="2026-11-30"),
                  dict(publicationTime="2026-12-02T11:59:00+00:00")):
   bad=dict(self.old,rows=[dict(self.old["rows"][0],**changes)])
   with self.assertRaises(ValueError):self.write(self.stored(bad),self.new)
   with self.assertRaises(ValueError):self.write(FakeError(404,"NoSuchKey"),bad)
  self.client.put_object.assert_not_called()

 def test_concurrent_replacement_or_creation_never_retried(self):
  self.client.put_object.side_effect=FakeError(412,"PreconditionFailed")
  for partial in (False,True):
   for prior in (self.stored(),FakeError(404,"NoSuchKey")):
    self.client.reset_mock()
    with self.assertRaises(FakeError):
     self.write(prior,self.snapshot(at=NOW+timedelta(hours=25),**self.later_trade()),partial)
    self.client.put_object.assert_called_once()
    self.client.get_object.assert_called_once()

 def test_readback_requires_exact_bytes(self):
  with self.assertRaisesRegex(ValueError,"readback"):self.write(self.stored(),self.new,readback=b"wrong")
  self.client.put_object.assert_called_once()
  self.assertEqual(self.client.get_object.call_count,2)

if __name__=="__main__":unittest.main()
