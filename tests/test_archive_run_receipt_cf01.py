import sys,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import archive_run_receipt_cf01 as m
NOW=datetime(2026,12,7,21,tzinfo=timezone.utc)
def rows(names):
    return [{"dataset":n,"storageStatus":"already_present","readbackVerified":True,"bytes":100,"publicPublication":False,"sha256":"a"*64,"privateValue":"do not copy"} for n in names]
class Receipt(unittest.TestCase):
    def fixtures(self):
        return rows(m.OBSERVATIONS)+[{"dataset":"scanner-observations","storageStatus":"permission_pending","publicPublication":False}],rows(m.STATISTICS)
    def build(self,a,b):
        return m.build(a,b,"123","1","b"*40,NOW)
    def test_complete_metadata_only(self):
        a,b=self.fixtures();d=self.build(a,b)
        self.assertEqual(d["verifiedObjects"],25)
        self.assertEqual(d["verifiedBytes"],2500)
        self.assertEqual(d["scannerRetentionStatuses"],["permission_pending"])
        self.assertNotIn("do not copy",str(d))
        self.assertFalse(d["publicPublication"])
        with patch.object(m,"verified_put",return_value="created") as put:
            receipt=m.store(object(),d)
            self.assertTrue(receipt["readbackVerified"])
            self.assertEqual(receipt["verifiedObjects"],25)
            self.assertTrue(put.call_args.args[2].startswith("archive-verification/v1/2026-12-07/"))
    def test_missing_duplicate_unverified_or_wrong_rights_refused(self):
        a,b=self.fixtures()
        for bad in (a[:-1],a+[a[0]], [dict(a[0],readbackVerified=False)]+a[1:],[dict(a[0],publicPublication=True)]+a[1:]):
            with self.assertRaises(ValueError):self.build(bad,b)
        with self.assertRaises(ValueError):self.build(a,[dict(b[0],sha256="bad")]+b[1:])
    def test_parse_bounded_and_prefixed(self):
        self.assertEqual(m.parse_lines('N85_STAT_ARCHIVE {"dataset":"x"}',True),[{"dataset":"x"}])
        with self.assertRaises(ValueError):m.parse_lines("x"*131073)
if __name__=="__main__":unittest.main()
