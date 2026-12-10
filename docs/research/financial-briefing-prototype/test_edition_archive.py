import json
from pathlib import Path
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from edition_archive import pack, replay, retain, read_regular, NAME, LIMIT, EDITION_PIN
from edition_manifest import canonical, digest

ROOT = Path(__file__).resolve().parents[3]
SEC = (ROOT/'data/sec-companyfacts/index.json').read_bytes()
BRREG = (ROOT/'docs/research/snapshots/brreg-2026-12-09-index.json').read_bytes()
BUNDLE = pack(SEC, BRREG)
PIN = digest(BUNDLE)


class Archive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.dest = self.root/NAME

    def retain(self, status, sec=SEC, brreg=BRREG):
        r = retain(self.root, sec, brreg)
        self.assertEqual(r['status'], status)
        self.assertIs(r['productionAuthorized'], False)
        self.assertIs(r['publicationAuthorized'], False)
        return r

    def test_exact_edition(self):
        self.assertEqual(digest(canonical(json.loads(BUNDLE)['edition'])), EDITION_PIN)
    def test_actual_replay(self):
        r = replay(BUNDLE, PIN, SEC, BRREG)
        self.assertEqual(r['sources']['SEC']['retainedObservations'], 33341)
        self.assertEqual(r['sources']['BRREG']['accounts'], 150)
        self.assertIsNone(r['dailyChange']); self.assertIsNone(r['weeklyChange'])
    def test_repeat_pack(self): self.assertEqual(pack(SEC,BRREG), BUNDLE)
    def test_pin_mismatch(self):
        with self.assertRaises(ValueError): replay(BUNDLE,'f'*64,SEC,BRREG)
    def test_self_rehashed_forgery(self):
        x = json.loads(BUNDLE); x['report']['sources']['SEC']['retainedObservations'] += 1
        raw = canonical(x)
        with self.assertRaises(ValueError): replay(raw,digest(raw),SEC,BRREG)
    def test_mutated_input(self):
        with self.assertRaises(ValueError): replay(BUNDLE,PIN,SEC+b' ',BRREG)
    def test_missing_input(self):
        with self.assertRaises(ValueError): replay(BUNDLE,PIN,None,BRREG)
    def test_retain_and_replay(self):
        r=self.retain('retained'); self.assertEqual(r['bundleSha256'],PIN)
        self.assertEqual(read_regular(self.dest),BUNDLE)
        self.assertEqual(replay(read_regular(self.dest),PIN,SEC,BRREG),json.loads(BUNDLE)['report'])
    def test_repeat_no_rewrite(self):
        self.retain('retained'); inode=self.dest.stat().st_ino
        self.retain('already_retained'); self.assertEqual(inode,self.dest.stat().st_ino)
    def test_conflict_no_replace(self):
        self.dest.write_bytes(b'old'); self.retain('conflicting_edition_hold')
        self.assertEqual(self.dest.read_bytes(),b'old')
    def test_bad_inputs_no_write(self):
        self.retain('archive_unavailable_or_invalid_hold',SEC,BRREG+b' ')
        self.assertFalse(self.dest.exists())
    def test_missing_directory(self):
        r=retain(self.root/'missing',SEC,BRREG); self.assertEqual(r['status'],'hold')
        self.assertFalse((self.root/'missing').exists())
    def test_symlink_file(self):
        target=self.root/'target'; target.write_bytes(BUNDLE); self.dest.symlink_to(target)
        self.retain('archive_unavailable_or_invalid_hold'); self.assertEqual(target.read_bytes(),BUNDLE)
    def test_symlink_directory(self):
        link=self.root/'link'; link.symlink_to(self.root,target_is_directory=True)
        self.assertEqual(retain(link,SEC,BRREG)['status'],'hold')
    def test_oversize(self):
        self.dest.write_bytes(b'x'*(LIMIT+1)); self.retain('archive_unavailable_or_invalid_hold')
    def test_concurrent(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows=list(pool.map(lambda _:retain(self.root,SEC,BRREG),range(8)))
        self.assertEqual(sum(r['status']=='retained' for r in rows),1)
        self.assertEqual(sum(r['status']=='already_retained' for r in rows),7)
        self.assertEqual(read_regular(self.dest),BUNDLE)
        self.assertEqual(list(self.root.iterdir()),[self.dest])
    def test_restored_bytes(self):
        self.retain('retained'); restored=self.root/'restored'; restored.mkdir()
        (restored/NAME).write_bytes(read_regular(self.dest))
        self.assertEqual(replay(read_regular(restored/NAME),PIN,SEC,BRREG),json.loads(BUNDLE)['report'])
