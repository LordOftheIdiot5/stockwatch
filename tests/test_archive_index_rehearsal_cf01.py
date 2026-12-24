import sys,unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import archive_index_rehearsal_cf01 as m
import archive_run_receipt_cf01 as receipts
from test_archive_run_receipt_cf01 import Receipt,MemoryClient,NOW

class Rehearsal(unittest.TestCase):
    def fixture(self):
        a,b=Receipt().fixtures()
        doc=receipts.build(a,b,"123","1","b"*40,NOW)
        pointer=receipts.pointer_for(doc)
        client=MemoryClient()
        client.objects[receipts.POINTER]=receipts.payload(pointer)
        client.objects[pointer["receiptKey"]]=receipts.payload(doc)
        return client,pointer
    def test_actual_producer_schema_indexes_and_replays(self):
        client,pointer=self.fixture()
        key,raw=m.read_current(client,NOW)
        self.assertEqual(key,pointer["receiptKey"])
        result=m.rehearse(key,raw)
        self.assertEqual(result["indexedDatasetRows"],26)
        self.assertEqual(result["verifiedObjects"],25)
        self.assertEqual(result["verifiedBytes"],2500)
        self.assertEqual(result["scannerRetentionStatuses"],["permission_pending"])
        self.assertFalse(result["productionD1Written"])
        self.assertEqual(client.writes,0)
    def test_corruption_staleness_and_missing_pointer(self):
        client,pointer=self.fixture()
        with self.assertRaises(ValueError):m.read_current(client,NOW+timedelta(days=4))
        client.objects[pointer["receiptKey"]]=b'{}'
        with self.assertRaises(ValueError):m.read_current(client,NOW)
        with self.assertRaises(ValueError):m.read_current(MemoryClient(),NOW)
    def test_adapter_refuses_incomplete_receipt(self):
        client,pointer=self.fixture()
        import json
        doc=json.loads(client.objects[pointer["receiptKey"]]);doc["datasets"].pop()
        raw=receipts.payload(doc);key=receipts.pointer_for(doc)["receiptKey"]
        with self.assertRaises(ValueError):m.rehearse(key,raw)
if __name__=="__main__":unittest.main()
