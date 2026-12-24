import sys,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from euronext_private_recovery_audit import audit

class PrivateRecovery(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,7,21,tzinfo=timezone.utc)
        self.report={"scope":"expanded_current_only_coverage_metadata","summaryVerification":{"exactQueueMatch":True},
            "remaining":3,"observedAt":self.now.isoformat(),"missing":[
                {"id":"a","mic":"XOSL","identityMappingAvailable":False},
                {"id":"b","mic":"XOSL","identityMappingAvailable":False},
                {"id":"c","mic":"XHEL","identityMappingAvailable":True}]}
        self.doc={"sourceDate":"2026-12-05"}
    def test_exact_intersection_and_no_identity_export(self):
        candidates=[{"listingId":"a","mic":"XOSL","isin":"NO0010096985"},
                    {"listingId":"b","mic":"MERK"},{"listingId":"covered","mic":"XOSL"}]
        with patch("euronext_private_recovery_audit.candidates_for_queue",return_value=candidates):
            out=audit(self.report,{},self.doc,self.now)
        self.assertEqual(out["privateCandidatesInMissingQueue"],1)
        self.assertEqual(out["publiclyUnmappedWithPrivateCandidate"],1)
        self.assertEqual(out["publiclyUnmappedWithoutPrivateCandidate"],1)
        self.assertEqual(out["byMic"],{"XOSL":1})
        self.assertNotIn("NO0010096985",str(out))
        self.assertFalse(out["publicMappingExport"])
    def test_invalid_report_refused_before_private_join(self):
        with patch("euronext_private_recovery_audit.candidates_for_queue") as c:
            for report in (dict(self.report,remaining=4),dict(self.report,observedAt=(self.now-timedelta(minutes=16)).isoformat()),dict(self.report,summaryVerification={})):
                with self.assertRaises(ValueError):audit(report,{},self.doc,self.now)
            c.assert_not_called()

if __name__=="__main__":unittest.main()
