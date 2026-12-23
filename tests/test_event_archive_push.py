"""Offline tests for event extraction and bounded D1 archive upload batches."""
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from push_archive import build_event_rows, pack_event_batches, post_batches


class EventArchivePush(unittest.TestCase):
    def test_private_events_recomputed_without_changing_news(self):
        item = {"id": "test", "ticker": "INSTA.OL", "relevance": "strong",
                "headline": "Instabank: närstående företag köper aktier",
                "eventTypes": [{"type": "major_holder_exit", "basis": "stale"}],
                "eventTaxonomyVersion": 1}
        before = json.dumps(item)
        rows = build_event_rows([item])
        self.assertEqual([r["eventType"] for r in rows], ["pdmr_associated_entity_trade"])
        self.assertEqual(json.dumps(item), before)
        self.assertEqual(build_event_rows([dict(item, relevance="review")]), [])

    def test_event_rows_are_stable_deduplicated_and_right_shaped(self):
        items = [{
            "id": "issuer:notice-1", "ticker": "INSTA.OL", "eventTaxonomyVersion": 1,
            "eventTypes": [
                {"type": "block_sale", "basis": "headline phrase: block sale"},
                {"type": "block_sale", "basis": "duplicate type"},
                {"type": "unknown_type", "basis": "ignore"},
                {"type": "bond_t2", "basis": "headline phrase: Tier 2"},
                {"type": "bond_at1", "basis": ""},
            ],
        }]
        now = datetime(2026, 12, 18, 8, 0, tzinfo=timezone.utc)
        rows = build_event_rows(items, now=now)
        self.assertEqual([r["eventType"] for r in rows], ["block_sale", "bond_t2"])
        block = next(r for r in rows if r["eventType"] == "block_sale")
        self.assertEqual(block["eventId"], "issuer:notice-1:block_sale:v1")
        self.assertEqual(block["newsItemId"], "issuer:notice-1")
        self.assertEqual(block["classifiedAt"], "2026-12-18T08:00:00Z")
        self.assertEqual(build_event_rows(items, now=now), rows)

    def test_unclassified_or_invalid_items_do_not_emit_events(self):
        items = [
            {"id": "a", "ticker": "A", "eventTypes": [{"type": "block_sale", "basis": "x"}]},
            {"id": "b", "ticker": "B", "eventTaxonomyVersion": 1,
             "eventTypes": [{"type": "block_sale", "basis": "x" * 501}]},
            {"id": "c", "ticker": "C", "eventTaxonomyVersion": 0,
             "eventTypes": [{"type": "block_sale", "basis": "valid"}]},
        ]
        self.assertEqual(build_event_rows(items), [])

    def test_event_batches_obey_count_and_utf8_byte_limits(self):
        rows = [{"eventId": str(i), "evidenceBasis": "ø" * 100} for i in range(205)]
        batches = list(pack_event_batches(rows))
        self.assertEqual([len(x) for x in batches], [200, 5])
        for batch in batches:
            self.assertLessEqual(len(batch), 200)
            self.assertLessEqual(len(json.dumps({"events": batch}, ensure_ascii=False,
                                                separators=(",", ":")).encode("utf-8")), 440_000)

    def test_post_batches_uses_authenticated_event_endpoint_and_checks_ack(self):
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return b'{"accepted":1}'
        with patch("push_archive.urllib.request.urlopen", return_value=Response()) as send:
            total = post_batches("https://example.test/api/events/ingest", "a" * 64,
                                 [[{"eventId": "e"}]], key="events")
        self.assertEqual(total, 1)
        request = send.call_args.args[0]
        self.assertEqual(request.full_url, "https://example.test/api/events/ingest")
        self.assertEqual(request.get_header("Authorization"), "Bearer " + "a" * 64)
        self.assertEqual(json.loads(request.data), {"events": [{"eventId": "e"}]})

    def test_post_batches_rejects_incomplete_acknowledgement(self):
        class Response:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return b'{"accepted":0}'
        with patch("push_archive.urllib.request.urlopen", return_value=Response()):
            with self.assertRaisesRegex(RuntimeError, "did not acknowledge"):
                post_batches("https://example.test/api/events/ingest", "a" * 64,
                             [[{"eventId": "e"}]], key="events")



    def test_malformed_event_fields_cannot_break_the_news_archive(self):
        item = {"id": "a", "ticker": "A", "eventTaxonomyVersion": 1,
                "eventTypes": [{"type": "block_sale", "basis": "sale"}]}
        for key, value in [("eventTypes", None), ("eventTypes", [{"type": []}]),
                           ("eventTaxonomyVersion", True), ("ticker", " " * 3),
                           ("id", "n" * 513), ("ticker", "A" * 41)]:
            self.assertEqual(build_event_rows([{**item, key: value}]), [])
        from push_archive import main
        with patch.dict("os.environ", {"STOCKWATCH_ARCHIVE_URL": "https://example.test/api/news/ingest",
                                      "STOCKWATCH_ARCHIVE_TOKEN": "a" * 64}), \
             patch("push_archive.load_items", return_value=[item]), \
             patch("push_archive.post_batches", return_value=1), \
             patch("push_archive.build_event_rows", side_effect=AssertionError("not enabled")):
            self.assertEqual(main([]), 0)

    def test_existing_archive_upload_does_not_enable_event_writes(self):
        from push_archive import main
        item = {"id": "a", "ticker": "A", "eventTaxonomyVersion": 1,
                "eventTypes": [{"type": "block_sale", "basis": "block sale"}]}
        with patch.dict("os.environ", {"STOCKWATCH_ARCHIVE_URL": "https://example.test/api/news/ingest",
                                      "STOCKWATCH_ARCHIVE_TOKEN": "a" * 64}), \
             patch("push_archive.load_items", return_value=[item]), \
             patch("push_archive.post_batches", return_value=1) as post:
            main([])
            self.assertEqual(post.call_count, 1)
            self.assertEqual(post.call_args.kwargs["key"], "items")
            post.reset_mock()
            main(["--include-events"])
            self.assertEqual([c.kwargs["key"] for c in post.call_args_list], ["items", "events"])

if __name__ == "__main__":
    unittest.main()
