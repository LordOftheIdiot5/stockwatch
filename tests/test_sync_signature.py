"""The command line must verify before touching the roster, including file input."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import sync_onboarding_registry as s


class Signature(unittest.TestCase):
    def test_forged_signature_fails_before_writes(self):
        prior=json.loads(s.SNAPSHOT.read_bytes())
        doc=dict(payload=dict(schema='stockwatch-company-registry/v1',generation=prior['generation']+1,
                              added=[],baseline=prior['baseline'],registryDigest='2'*64),
                 signature=dict(alg='Ed25519',kid='f9c2368b09dafece',value='A'*86))
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'registry.json'
            path.write_text(json.dumps(doc))
            with patch.object(s,'write_json') as write, patch.object(s,'sync',wraps=s.sync) as sync:
                self.assertEqual(s.main(['--registry',str(path)]),1)
                sync.assert_not_called()
                write.assert_not_called()

    def test_revision_requires_exact_watchlist(self):
        watch=json.loads(s.WATCHLIST.read_bytes())
        original=copy.deepcopy(watch)
        rows=[{**{k:r[k] for k in ['name','mic','sector','isin']},'id':r['ticker']}
              for r in watch['tickers'] if r['ticker'] in ('EIOF.OL','ELLOS.ST')]
        s.check_revision({'listingRevision':{'rows':rows}},watch)
        for invalid in ({}, {'listingRevision':{'rows':rows[:1]}}):
            with self.assertRaises(ValueError):
                s.check_revision(invalid,watch)
        rows[0]['isin']='XX0000000000'
        with self.assertRaises(ValueError):
            s.check_revision({'listingRevision':{'rows':rows}},watch)
        self.assertEqual(watch,original)

    def test_unreachable_rejects_legacy_signed_marker(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'last.json'
            path.write_text(json.dumps({'signed':True,'generation':44}))
            with patch.object(s,'SNAPSHOT',path), patch.object(s,'fetch_registry',side_effect=TimeoutError), patch.object(s,'write_json') as write:
                self.assertEqual(s.main([]),1)
                write.assert_not_called()
