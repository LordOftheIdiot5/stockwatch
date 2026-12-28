"""Aquis weekend rule: a batch that only the weekend made too old is expected, not a failure."""
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import aquis_free_current as a  # noqa: E402

ID = "ref:XHEL:EX"
FRIDAY_ROW = {"listingId": ID, "isin": "FI0009000681", "mic": "XHEL", "currency": "EUR", "executionMic": "AQEU",
              "kind": "alternate_venue_last_continuous_trade", "price": "4.50000", "date": "2026-12-11",
              "tradeTime": "2026-12-11T15:00:00+00:00", "publicationTime": "2026-12-11T15:00:01+00:00"}
MONDAY_0620 = datetime(2026, 12, 14, 6, 20, tzinfo=timezone.utc)
MONDAY_1310 = datetime(2026, 12, 14, 13, 10, tzinfo=timezone.utc)


class WeekendGap(unittest.TestCase):
    def test_batches_seen_in_the_runs_of_14_15_21_and_22_december(self):
        at = lambda day, hour: datetime(2026, 12, day, hour, 25, tzinfo=timezone.utc)
        for dates, now in ((["2026-12-10"], at(14, 6)), (["2026-12-11"], at(14, 13)), (["2026-12-11"], at(15, 2)),
                           (["2026-12-11"], at(15, 6)), (["2026-12-17"], at(21, 6)), (["2026-12-18"], at(21, 21)),
                           (["2026-12-18"], at(22, 6))):
            self.assertTrue(a.weekend_gap(dates, now), (dates, now))

    def test_not_a_gap(self):
        self.assertFalse(a.weekend_gap([], MONDAY_0620))
        # An older batch on Monday is a real stale source, and so is Thursday's after the file should have moved on.
        self.assertFalse(a.weekend_gap(["2026-12-09"], MONDAY_0620))
        self.assertFalse(a.weekend_gap(["2026-12-11", "2026-12-09"], MONDAY_0620))
        self.assertFalse(a.weekend_gap(["2026-12-10"], MONDAY_1310))
        # Tuesday: Friday's trades are expected in the morning only, Thursday's never.
        self.assertFalse(a.weekend_gap(["2026-12-11"], datetime(2026, 12, 15, 13, 15, tzinfo=timezone.utc)))
        self.assertFalse(a.weekend_gap(["2026-12-10"], datetime(2026, 12, 15, 6, 25, tzinfo=timezone.utc)))
        # Any other weekday keeps failing on an expired batch.
        self.assertFalse(a.weekend_gap(["2026-12-14"], datetime(2026, 12, 16, 13, 10, tzinfo=timezone.utc)))

    def test_monday_friday_rows_are_expired_by_the_48h_rule(self):
        with self.assertRaises(a.ExpiredCandidates) as exc:
            a.project([FRIDAY_ROW], {ID: {"mic": "XHEL"}}, MONDAY_0620)
        self.assertEqual(exc.exception.dates, ["2026-12-11"])


class HolidayBoundary(unittest.TestCase):
    def test_monday_definitions_are_not_a_weekend_hold(self):
        now=datetime(2026,12,28,6,20,tzinfo=timezone.utc)
        mapping={("FI0009000681","EUR"):{"listingId":ID,"mic":"XHEL"}}
        raw=b'{{"msgType_":8},"security_":{"securityId_":7,"isin_":"FI0009000681","currency_":"EUR","mic_":"XHEL","testStock_":0,"isPricedAsRate_":0,"tradeable_":1}}'
        fetch=mock.Mock(return_value=raw)
        with self.assertRaisesRegex(ValueError,"definitions only"):
            a.collect_splits(mapping,{ID:{"mic":"XHEL"}},now,fetch)
        fetch.assert_called_once_with(a.EU_FILES["OTH"])

    def test_closed_session_trade_cannot_reach_publication(self):
        for day in ("24","25","31"):
            stamp="2026-12-"+day
            row=dict(FRIDAY_ROW,date=stamp,tradeTime=stamp+"T11:00:00+00:00",publicationTime=stamp+"T11:01:00+00:00")
            with self.assertRaisesRegex(ValueError,"closed Nordic session"):
                a.project([row],{ID:{"mic":"XHEL"}},datetime(2027,1,1,6,tzinfo=timezone.utc))


class MainExit(unittest.TestCase):
    def run_main(self, now, rows, argv):
        fake = mock.MagicMock(wraps=datetime)
        fake.now.return_value = now
        with mock.patch.object(a, "datetime", fake), \
             mock.patch.object(a, "targets", return_value=({}, {ID: {"mic": "XHEL"}})), \
             mock.patch.object(a, "private_records", return_value=[]), \
             mock.patch.object(a, "collect_splits", return_value=(rows, {})), \
             mock.patch("oslo_source_identities_n59c.load", side_effect=lambda inv: inv), \
             mock.patch.object(a, "publish") as publish, \
             mock.patch.object(sys, "argv", ["aquis_free_current.py", *argv]):
            a.main()
        return publish

    def test_no_trade_incident_never_publishes(self):
        import io
        with mock.patch.object(a,"targets",return_value=({},{})), \
             mock.patch.object(a,"private_records",return_value=[]), \
             mock.patch.object(a,"collect_splits",side_effect=a.NoTradeEvidence({"OTH":{"status":"definitions_only"}})), \
             mock.patch.object(a,"publish") as publish, \
             mock.patch.object(sys,"argv",["aquis_free_current.py","--publish"]), \
             mock.patch("sys.stdout",new_callable=io.StringIO) as output:
            a.main()
        publish.assert_not_called()
        self.assertIn("::warning::",output.getvalue())
        self.assertIn("no_trade_evidence",output.getvalue())
        self.assertNotIn("sourceDate",output.getvalue())

    def test_monday_publish_run_exits_cleanly_without_publishing(self):
        publish = self.run_main(MONDAY_0620, [FRIDAY_ROW], ["--publish"])
        publish.assert_not_called()

    def test_stale_batch_midweek_still_fails(self):
        wednesday = datetime(2026, 12, 16, 6, 20, tzinfo=timezone.utc)
        with self.assertRaises(a.ExpiredCandidates):
            self.run_main(wednesday, [FRIDAY_ROW], ["--publish"])



    def test_preserved_full_or_partial_snapshot_does_not_claim_success(self):
        import io
        now = datetime(2026,12,12,6,20,tzinfo=timezone.utc)
        for partial in (False, True):
            stats = {} if partial else {k: {"status": "ok"} for k in a.EU_SPLIT_MICS}
            with mock.patch.object(a,"datetime",wraps=datetime) as clock, \
                 mock.patch.object(a,"targets",return_value=({}, {ID: {"mic": "XHEL"}})), \
                 mock.patch.object(a,"private_records",return_value=[]), \
                 mock.patch.object(a,"collect_splits",return_value=([FRIDAY_ROW],stats)), \
                 mock.patch("oslo_source_identities_n59c.load", side_effect=lambda inv: inv), \
                 mock.patch.object(a,"publish",return_value=False) as publish, \
                 mock.patch.object(sys,"argv",["aquis_free_current.py","--publish"]), \
                 mock.patch("sys.stdout",new_callable=io.StringIO) as output:
                clock.now.return_value = now
                a.main()
            publish.assert_called_once()
            self.assertIs(publish.call_args.kwargs["partial"],partial)
            line = output.getvalue().split("AQUIS_CURRENT ")[1]
            receipt = a.json.loads(line)
            self.assertEqual(receipt["status"],"partial_preserved_previous" if partial else "preserved_previous")
            for field in ("publicationAccepted","snapshotReadback","publicWebsiteReadback"):
                self.assertIs(receipt[field],False)


if __name__ == "__main__":
    unittest.main()
