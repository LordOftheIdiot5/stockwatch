"""Offline fixture; synthetic claim, recorded index metadata and reconstructed bytes."""
import copy
import json
import subprocess
import unittest
from pathlib import Path
from verify_port_recovery import verify, DIGEST, RECEIPT, PREFIX, DATASET, SOURCE, LICENSE
ROOT=Path(__file__).resolve().parents[2]
snapshot=json.loads((ROOT/"data/shipping-ports.json").read_text(encoding="utf-8"))
def enc(x):return json.dumps(x,ensure_ascii=False).encode()
class TestRecovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        code="""
import {readFileSync} from 'node:fs';
import {inspectPortArchive} from './deploy/cloudflare-migration/port-throughput-r2.mjs';
const s=JSON.parse(readFileSync('data/shipping-ports.json','utf8'));
const rows=s.series.flatMap(x=>x.history.map(p=>({indicator:{id:'IS.SHP.GOOD.TU'},countryiso3code:x.countryCode,date:p.date.slice(0,4),value:p.value})));
const c=await inspectPortArchive(s,new TextEncoder().encode(JSON.stringify([{pages:1},rows])),'2026-12-09T02:17:12.163Z');
process.stdout.write(Buffer.from(c.bytes));
"""
        cls.raw=subprocess.check_output(["node","--input-type=module","-e",code],cwd=ROOT)
    def setUp(self):
        self.claim={"schemaVersion":1,"scope":"single-port-version-attempt","contentSha256":DIGEST,"archiveReceiptSha":RECEIPT,"claimedAt":"2026-12-09T02:17:11.000Z","expiresAt":"2026-12-09T02:21:00.000Z","publicPublication":False}
        self.query=[{"success":True,"meta":{"rows_written":0,"changed_db":False},"results":[{"content_sha":DIGEST,"object_key":PREFIX+"objects/"+DIGEST+".json","dataset":DATASET,"byte_count":9615,"observations":225,"series":15,"through_date":"2024-12-31","first_indexed_check":"2026-12-09T02:17:12.163Z","response_sha":"c5199484d4e04a00fb155680575eecb15f8568d30caaeab161e1c4bf8472a1cf","source_url":SOURCE,"license":LICENSE}]}]
    def run_check(self,raw=None,snap=None):
        return verify(enc(self.claim),self.raw if raw is None else raw,enc(self.query),snapshot if snap is None else snap)
    def test_restore(self):
        r=self.run_check()
        self.assertEqual((r["status"],r["observations"],r["series"],r["restoredIndexRows"]),("verified",225,15,1))
        self.assertFalse(r["fullArchiveRecoveryVerified"])
    def test_corrupt_bytes(self):
        with self.assertRaisesRegex(ValueError,"content-digest"):self.run_check(self.raw+b" ")
    def test_wrong_receipt(self):
        self.claim["archiveReceiptSha"]="a"*64
        with self.assertRaisesRegex(ValueError,"claim-identity"):self.run_check()
    def test_wrong_window(self):
        self.claim["expiresAt"]="2026-12-09T02:22:00.000Z"
        with self.assertRaisesRegex(ValueError,"claim-window"):self.run_check()
    def test_wrong_response(self):
        self.query[0]["results"][0]["response_sha"]="a"*64
        with self.assertRaisesRegex(ValueError,"response-digest"):self.run_check()
    def test_write_metadata(self):
        self.query[0]["meta"]["rows_written"]=1
        with self.assertRaisesRegex(ValueError,"d1-read-only"):self.run_check()
    def test_missing_index(self):
        self.query[0]["results"]=[]
        with self.assertRaisesRegex(ValueError,"exact-version-row"):self.run_check()
    def test_parity(self):
        snap=copy.deepcopy(snapshot)
        snap["series"][0]["history"][0]["value"]+=1
        with self.assertRaisesRegex(ValueError,"historical-parity"):self.run_check(snap=snap)
if __name__=="__main__":unittest.main()
