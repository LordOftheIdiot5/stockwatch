import unittest, tempfile, json
from pathlib import Path
from scripts.news_archive_index import build

class ArchiveTest(unittest.TestCase):
    def test_preserves_conflicting_observations(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            records=[{"url":"https://example.test/a","ticker":"A","identityTier":"issuer_verified","published":"2026-01-01"},{"url":"https://example.test/a","ticker":"B","identityTier":"named_reference","published":"2026-02-01"}]
            for folder,row in zip(("news-store","news-universe"),records):
                p=root/"data"/folder;p.mkdir(parents=True);(p/"2026-02.json").write_text(json.dumps({"items":[row]}))
            result=build(root);self.assertEqual(len(result),1);self.assertEqual([x["record"] for x in next(iter(result.values()))["observations"]],records)
            self.assertEqual(build(root),result)
