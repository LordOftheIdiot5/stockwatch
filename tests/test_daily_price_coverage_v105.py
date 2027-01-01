"""V105 daily price target, exchange coverage and recovery queue assertions."""
from __future__ import annotations

import copy
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from daily_price_coverage_v105 import build, review_directory_gaps, review_venue_routes


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


class TestPrivateSessionReview(unittest.TestCase):
    def setUp(self):
        import daily_price_coverage_v105 as audit
        self.audit = audit
        self.at = datetime(2027, 1, 1, 16, 6, tzinfo=timezone.utc)
        self.row = dict(id="x", issuer="issuer", mic="XSTO", date="2026-12-30",
                        source="Scan", retained=False, incomplete=False)

    def review(self, cache=None, **changes):
        return self.audit._session_review(self.row | changes, self.at,
                                          self.audit.freshness.CALENDAR_VERSION, cache or {})

    def test_completed_sessions_are_venue_local_and_never_promote_retained(self):
        for mic, day in (("XSTO", "2026-12-30"), ("XNSE", "2027-01-01"),
                         ("XTSE", "2026-12-31"), ("XZAG", "2026-12-30"),
                         ("XKRX", "2026-12-30"), ("XTAI", "2026-12-31"),
                         ("XPAR", "2026-12-31"), ("XHKG", "2026-12-31")):
            with self.subTest(mic=mic):
                r = self.review(mic=mic, date=day, retained=True)
                self.assertEqual((r["status"], r["session"]), ("retained_on_date", day))
                self.assertTrue(r["retained"])
        self.assertEqual(self.review()["status"], "on_date")
        self.assertEqual(self.review(mic="XZAG", date="2026-12-23")["status"], "older")
        self.assertEqual(self.review(source="Share class")["status"], "pair_only")
        self.assertEqual(self.review(incomplete=True)["status"], "incomplete")
        self.assertEqual(self.review(date="2026-12-31")["status"], "incomplete")

    def test_no_guessing_outside_calendar_or_during_old_replay(self):
        self.assertEqual(self.review(mic="XXXX")["status"], "unknown_calendar")
        for date_string in ("2027-01-02", "2026-02-30", None):
            with self.assertRaises(ValueError):
                self.review(date=date_string)
        self.assertIsNone(self.audit._review_date("XSTO", self.at, "cash-dec2026-v1"))
        self.at = self.at.replace(day=4)
        self.assertEqual(self.review(mic="XHKG")["status"], "unknown_calendar")
        self.at = self.at.replace(month=2)
        self.assertEqual(self.review()["status"], "unknown_calendar")

    def test_session_changes_at_local_close_only(self):
        self.at = self.at.replace(day=4, hour=15, minute=24)
        self.assertEqual(self.review(mic="XOSL")["session"], "2026-12-30")
        self.at = self.at.replace(minute=25)
        self.assertEqual(self.review(mic="XOSL")["session"], "2027-01-04")
        self.assertEqual(self.review(mic="XNYS")["session"], "2026-12-31")

    def test_recovery_requires_exact_nordic_mapping(self):
        data = dict(date="2026-12-29", source="Cboe Europe", currency="SEK", isin="SE0015811955")
        entry = dict(mic="XSTO", currency="SEK", matched="2026-12-30", code="INVE-B.ST",
                     isin=data["isin"])
        self.assertEqual(self.review({"x": entry}, **data)["action"], "check_existing_nordic_rotation")
        for bad in ({"mic": "XCSE"}, {"currency": "DKK"}, {"isin": "SE0000396061"},
                    {"matched": "2027-01-02"}):
            self.assertEqual(self.review({"x": entry | bad}, **data)["action"], "verify_nordic_mapping")
        self.assertEqual(self.review({"x": entry, "other": entry}, **data)["action"], "verify_nordic_mapping")
        data["isin"] = None
        self.assertEqual(self.review({"x": entry}, **data)["action"], "verify_nordic_identity")
        self.assertEqual(self.review(id="BLUE.ST", date="2026-11-19")["action"],
                         "verify_ngm_identity_currency")

    def test_zero_change_is_valid_but_missing_zero_and_conflicting_quote_are_not(self):
        from unittest.mock import patch
        score, queue = build(read("data/listing-coverage-v1.json"), read("data/signals.json"),
                             read("data/source-health.json"), read("scripts/source_entitlements_v102.json"),
                             grid=read("data/grid-listing-expansion-v1.json"))
        self.audit.attach_directory(score, queue)
        marker = "const security = quote.inventoryIsin"
        for mutation in ("quote.changePct=0", "quote.close=0", "delete quote.close", "quote.mic='XXXX'"):
            script = self.audit._DIRECTORY_JS.replace(marker, mutation + "; " + marker)
            with self.subTest(mutation=mutation), patch.object(self.audit, "_DIRECTORY_JS", script):
                if mutation == "quote.changePct=0":
                    self.assertEqual(len(self.audit.review_listing_sessions(score)["rows"]),
                                     score["directory"]["listings"])
                else:
                    with self.assertRaises(ValueError):
                        self.audit.review_listing_sessions(score)

    def test_full_directory_replays_without_mutating_files_or_snapshot(self):
        score, queue = build(read("data/listing-coverage-v1.json"), read("data/signals.json"),
                             read("data/source-health.json"), read("scripts/source_entitlements_v102.json"),
                             grid=read("data/grid-listing-expansion-v1.json"))
        self.audit.attach_directory(score, queue)
        self.assertNotIn("sessions", queue["directoryRecovery"])
        self.assertNotIn("sessions", score["directory"])
        before = copy.deepcopy(score)
        report = self.audit.review_listing_sessions(score)
        self.assertFalse(report["publicPublication"])
        self.assertEqual(score, before)
        rows = {r["id"]: r for r in report["rows"]}
        self.assertEqual(len(rows), score["directory"]["listings"])
        self.assertEqual(sum(sum(c.values()) for c in report["actionsBySource"].values()), len(rows))
        self.assertEqual(sum(report["counts"].values()), len(rows))
        self.assertEqual(sum(r["retained"] for r in rows.values()), score["directory"]["retained"])
        self.assertFalse(any("close" in r or "symbol" in r for r in rows.values()))
        recovery = queue["directoryRecovery"]
        for r in recovery["missing"]:
            self.assertEqual(rows[r["id"]]["status"], "missing")
            self.assertIsNone(rows[r["id"]]["date"])
        for r in recovery["excluded"]:
            self.assertEqual(rows[r["id"]]["status"], "retired")
        for fallback in recovery["scannerFallbacks"]:
            row = rows[fallback["id"]]
            self.assertEqual((row["source"], row["date"]), (fallback["source"], fallback["date"]))
        with self.assertRaises(ValueError):
            self.audit.review_listing_sessions(score | {"generated": "2000-01-01T00:00:00Z"})
        with self.assertRaises(ValueError):
            self.audit.review_listing_sessions(score | {"calendarVersion": "other"})
        score["directory"]["generation"] += 1
        with self.assertRaises(ValueError):
            self.audit.review_listing_sessions(score)


class TestGapEvidence(unittest.TestCase):
    def setUp(self):
        self.recovery = dict(
            status="reconciled", reviewStatus="review", scannedAt="2026-12-30T12:15:00Z",
            listings=1, dated=0, excluded=[], missing=[dict(
                id="new", issuer="company", mic="XHEL", isin="FI4000586409",
                observedAt="2026-12-30T12:15:00Z", conflict=False, review={"action": "mapping"})])
        self.gap = self.recovery["missing"][0]
        self.binding = dict(listingId="new", issuer="company", instrumentId="instrument-1",
                            provider="example", symbol="EXAMPLE", mic="XHEL", segmentMic="XHEL",
                            shareClass="ordinary", currency="EUR", isin="FI4000586409",
                            checkedAt="2026-12-30", evidenceRef="listing-review", verified=True)
        self.receipt = dict(self.binding, evidenceRef="provider-check")

    def check_hold(self, expected, bindings=None, receipts=None):
        result = review_directory_gaps(self.recovery,
            [self.binding] if bindings is None else bindings,
            [self.receipt] if receipts is None else receipts)
        self.assertEqual(result["counts"], {expected: 1})
        self.assertEqual(result["rows"][0]["hold"], expected)
        self.assertTrue(result["rows"][0]["nextCheck"])

    def test_existing_directory_and_new_arrivals(self):
        recovery = read("data/daily-price-recovery-v105.json")["directoryRecovery"]
        original = copy.deepcopy(recovery)
        report = review_directory_gaps(recovery)
        self.assertEqual(recovery, original)
        gaps = recovery["missing"] + recovery["excluded"]
        self.assertEqual([r["id"] for r in report["rows"]], [r["id"] for r in gaps])
        self.assertTrue(all(r["nextCheck"] for r in report["rows"]))
        self.assertEqual(sum(report["counts"].values()), recovery["listings"] - recovery["dated"])
        summary = read("data/daily-price-coverage-v105.json")["directory"]
        self.assertEqual(report["scannedAt"], summary["scannedAt"])
        expected = {k: v for k, v in summary["gapReview"]["counts"].items() if v}
        self.assertEqual(report["counts"], expected)
        if recovery["scannedAt"] == "2026-12-30T20:50:49+00:00":
            self.assertEqual(report["counts"], dict(identity=3, mapping=1, segment=1,
                                                    shareClass=2, venue=5, retired=1))
        recovery["missing"].append(dict(self.gap, observedAt=recovery["scannedAt"]))
        recovery["listings"] += 1
        updated = review_directory_gaps(recovery)
        self.assertEqual(updated["rows"][-1-len(recovery["excluded"])]["id"], "new")
        self.assertEqual(len(updated["rows"]), len(gaps)+1)

    def test_match_can_only_request_a_rights_check(self):
        self.check_hold("permission")
        self.receipt.update(display=True, licensed=True, rawValue=12345, privateNote="secret")
        result = review_directory_gaps(self.recovery, [self.binding], [self.receipt])
        self.check_hold("source")
        self.assertEqual(result["rights"], dict.fromkeys(
            ("collection", "display", "retention", "export"), "unverified"))
        for hidden in ("12345", "secret", "EXAMPLE", "provider-check"):
            self.assertNotIn(hidden, json.dumps(result))

    def test_unverified_revoked_and_superseded_evidence(self):
        for row in (self.binding, self.receipt):
            for change in (dict(verified=False), dict(verified=1), dict(status="unverified"),
                           dict(revoked=True), dict(superseded=True), dict(status="revoked")):
                with self.subTest(role=row["evidenceRef"], change=change):
                    args = "bindings" if row is self.binding else "receipts"
                    self.check_hold("source", **{args: [dict(row, **change)]})

    def test_missing_source_and_unverified_venue(self):
        self.check_hold("source", receipts=[])
        self.check_hold("mapping", bindings=[])
        self.gap["review"]["action"] = "venue"
        self.check_hold("venue", bindings=[])
        self.receipt["evidenceRef"] = self.binding["evidenceRef"]
        self.check_hold("source")

    def test_stale_and_future_evidence(self):
        for evidence in (self.binding, self.receipt):
            for bad in ("2026-12-29", "2026-12-31", "2026-02-30", None):
                evidence["checkedAt"] = bad
                self.check_hold("stale")
            evidence["checkedAt"] = "2026-12-30"
        self.gap["observedAt"] = "2026-12-29T12:15:00Z"
        self.check_hold("stale")

    def test_exact_identity_and_no_reassignments(self):
        for field in ("issuer", "instrumentId", "isin", "mic", "segmentMic", "shareClass",
                      "symbol", "provider", "currency", "figi"):
            with self.subTest(field=field):
                self.check_hold("reassigned", receipts=[dict(self.receipt, **{field: "OTHER"})])
        self.check_hold("source", receipts=[dict(self.receipt, listingId="other", symbol="OTHER")])
        self.gap["isin"] = None
        self.check_hold("identity")

    def test_duplicate_and_other_listing_claims(self):
        self.check_hold("ambiguous", bindings=[self.binding] * 2)
        self.check_hold("ambiguous", receipts=[self.receipt] * 2)
        for override in ({"symbol": "other"}, {"instrumentId": "other"}):
            sibling = dict(self.receipt, listingId="sibling", **override)
            self.check_hold("ambiguous", receipts=[self.receipt, sibling])

    def test_segment_and_class_evidence(self):
        self.check_hold("segment", receipts=[dict(self.receipt, segmentMic="")])
        self.check_hold("shareClass", receipts=[dict(self.receipt, shareClass="unknown")])
        self.gap.update(classHint="A", otherClassPriced=True)
        self.gap["review"]["action"] = "shareClass"
        self.check_hold("shareClass")
        self.binding["shareClass"] = self.receipt["shareClass"] = "A"
        self.check_hold("permission")
        self.binding["segmentMic"] = self.receipt["segmentMic"] = "MERK"
        self.check_hold("segment")

    def test_directory_conflicts_fail_closed(self):
        self.gap["conflict"] = True
        self.check_hold("conflict")
        self.recovery["missing"].append(self.gap)
        self.recovery["listings"] += 1
        with self.assertRaises(ValueError):
            review_directory_gaps(self.recovery)
        self.recovery["missing"].pop()
        with self.assertRaises(ValueError):
            review_directory_gaps(self.recovery)


class TestVenueRoutes(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.day = "2026-12-31"
        stamp = self.day + "T10:00:00Z"
        self.lumi = "registry:XOSL:BBG00Z5NB325"
        self.recovery = dict(status="reconciled", reviewStatus="review", generation=3, listings=6,
                             dated=0, missing=[], excluded=[], scannedAt=stamp)
        self.admissions = dict(signed=True, generation=3, added=[], baseline={}, listingRevision={},
                               proof=dict(fields={}, signature={}), kid="test", payloadHash="test")
        verifier = patch("sync_onboarding_registry.verify", return_value=dict(generation=3, kid="test", payloadHash="test"))
        self.verify = verifier.start()
        self.addCleanup(verifier.stop)
        self.grid = dict(schemaVersion=1, reviewed="2026-12-04", records=[dict(
            id="grid:XIST:ASTOR", mic="XIST", isin="TREASTR00013", name="Example", symbol="ASTOR",
            isinReviewed="2026-12-04", identityStatus="source_linked_listing_reference",
            isinEvidence="official_disclosure", listingSource="https://www.kap.org.tr/test",
            isinSource="https://www.kap.org.tr/notice")])
        self.oslo = dict(schemaVersion=1, reviewed="2026-12-04", records=[dict(
            listingId=self.lumi, registryMic="XOSL", registryFigi=self.lumi.split(":")[-1],
            registryName="Example", mic="MERK", isin="NO0010927288", currency="NOK", symbol="LUMI",
            identityStatus="reviewed_exchange_issuer_match", quoteEligibility="segment_source_review_required",
            source="https://live.euronext.com/test")])
        for lid, mic, isin in (("AEL.XASX", "XASX", "AU0000361909"), ("APRILA.NOTC", "NOTC", "NO0010816473"),
                               ("ELT.XWAR", "XWAR", "PLELEKT00016"), ("RMDX.XNGM", "XNGM", "SE0011451921"),
                               ("grid:XIST:ASTOR", "XIST", "TREASTR00013"), (self.lumi, "XOSL", None)):
            if "." in lid:
                symbol = lid.split(".")[0]
                self.admissions["added"].append(dict(id=f"listing:{mic}:{symbol}", name="Example", kind="listed",
                                                     symbol=symbol, status="enabled", mic=mic, isin=isin))
            self.recovery["missing"].append(dict(id=lid, issuer=lid, mic=mic, isin=isin, conflict=False,
                figi=lid.split(":")[-1] if lid == self.lumi else None, observedAt=stamp,
                review=dict(action="venue" if isin else "segment",
                            segment=None if isin else dict(mic="MERK", isin="NO0010927288", reviewed="2026-12-04"))))
        self.gaps = {r["id"]: r for r in self.recovery["missing"]}

    def routes(self, *records):
        result = review_venue_routes(self.recovery, self.admissions, self.grid, self.oslo, records)
        self.assertEqual(set(result["rights"].values()), {"unverified"})
        return {r["id"]: r for r in result["rows"]}

    def test_exact_exchange_reference_remains_private_and_requires_provider_review(self):
        rows = self.routes()
        self.assertTrue(all(r["nextCheck"] == "exchangeRecord" for r in rows.values()))
        self.assertEqual(set(rows), {"AEL.XASX", "APRILA.NOTC", "ELT.XWAR", "RMDX.XNGM",
                                         "grid:XIST:ASTOR", self.lumi})
        self.assertEqual(rows["ELT.XWAR"]["reference"]["exchangeSymbol"], "ELT")
        self.assertEqual(rows["grid:XIST:ASTOR"]["reference"]["currency"], "TRY")
        seed = rows[self.lumi]["reference"]
        self.assertEqual((seed["mic"], seed["segmentMic"]), ("XOSL", "MERK"))
        item = dict(seed, status="verified_current", checkedAt=self.day, shareClass="ordinary",
                    source="https://live.euronext.com/test-record")
        self.assertEqual(self.routes(item)[self.lumi]["nextCheck"], "providerReview")
        for update in (dict(mic="MERK"), dict(segmentMic="XOSL"), dict(shareClass="B"), dict(currency="SEK"),
                       dict(exchangeSymbol="OTHER"), dict(issuer="Other"), dict(isin="PLELEKT00016"),
                       dict(status="superseded"), dict(superseded=True), dict(checkedAt="2026-01-01"),
                       dict(checkedAt="2099-12-01"), dict(source=None), dict(source="https://live.euronext.com.evil/id")):
            with self.subTest(update=update):
                self.assertNotIn("route", self.routes(dict(item, **update))[self.lumi])
        for duplicate in (item, dict(item, listingId="other", isin="PLELEKT00016", exchangeSymbol="lumi")):
            self.assertEqual(self.routes(item, duplicate)[self.lumi]["nextCheck"], "ambiguous")

    def test_anchors_require_signed_admissions_current_generation_and_dated_sources(self):
        self.recovery["generation"] += 1
        self.assertEqual(self.routes()["ELT.XWAR"]["nextCheck"], "admission")
        self.recovery["generation"] -= 1
        self.grid["records"][0]["currency"] = "EUR"
        self.assertEqual(self.routes()["grid:XIST:ASTOR"]["nextCheck"], "currency")
        self.grid["records"][0].pop("currency")
        self.oslo["records"][0]["superseded"] = True
        self.assertEqual(self.routes()[self.lumi]["nextCheck"], "conflict")
        self.oslo["records"][0].pop("superseded")
        self.verify.side_effect = ValueError("invalid signature")
        self.grid["reviewed"] = "2099-10-10"
        self.oslo["records"].append(copy.deepcopy(next(r for r in self.oslo["records"] if r["listingId"] == self.lumi)))
        rows = self.routes()
        self.assertEqual(rows[self.lumi]["nextCheck"], "ambiguous")
        self.assertEqual(rows["ELT.XWAR"]["nextCheck"], "admission")
        self.assertEqual(rows["grid:XIST:ASTOR"]["nextCheck"], "grid")
        self.oslo["records"].pop()
        self.gaps[self.lumi]["review"]["segment"]["mic"] = "XOSL"
        self.assertEqual(self.routes()[self.lumi]["nextCheck"], "segment")


class TestDailyPriceCoverageV105(unittest.TestCase):
    def test_private_gap_reviews_show_only_reconciled_totals_in_public_score(self):
        import daily_price_coverage_v105 as audit
        score, queue = build(self.coverage, self.signals, self.health, self.rights,
                             grid=read("data/grid-listing-expansion-v1.json"))
        audit.attach_directory(score, queue)
        rec = queue["directoryRecovery"]
        d = score["directory"]
        self.assertEqual(rec["reviewStatus"], "review")
        counts = d["gapReview"]["counts"]
        self.assertEqual(counts["retired"], len(rec["excluded"]))
        self.assertEqual(sum(counts.values()), d["missing"])
        rows = {r["id"]: r for r in rec["missing"]}
        for r in rows.values():
            self.assertNotIn(r["id"], json.dumps(d))
            self.assertEqual(r["observedAt"], d["scannedAt"])
            self.assertEqual(r["review"]["rights"], dict.fromkeys(
                ("collection", "display", "retention", "export"), "unverified"))
        if d["scannedAt"] == "2026-12-30T11:07:03+00:00":
            self.assertEqual(counts, dict(retired=1, conflict=0, segment=1, shareClass=2,
                                          identity=3, venue=4, mapping=1))
            lumi = rows["registry:XOSL:BBG00Z5NB325"]
            self.assertEqual(lumi["review"]["segment"]["mic"], "MERK")
            self.assertIsNone(lumi["isin"])
            self.assertEqual(rows["registry:XSTO:BBG000BC0YZ7"]["classHint"], "A")
            self.assertEqual(rows["registry:XSTO:BBG012Q9GH92"]["classHint"], "B")

    def test_ambiguous_or_future_evidence_never_advances_a_gap(self):
        import daily_price_coverage_v105 as audit
        from unittest.mock import patch
        score, queue = build(self.coverage, self.signals, self.health, self.rights,
                             grid=read("data/grid-listing-expansion-v1.json"))
        anchor = "const decisions=recovery.missing.map"
        for change in ("", "segment.registryFigi='BAD'",
                       "oslo.reviewed='2099-01-01'", "segment.isin='bad'",
                       "segment.registryMic='XPAR'", "gap.conflict=true"):
            simulate = """
            const gap={id:'registry:XOSL:BBG00Z5NB325',mic:'XOSL',figi:'BBG00Z5NB325',isin:null};
            registry.byId.set(gap.id,{registryMic:gap.mic,figi:gap.figi,status:'unresolved',checkedAt:'2026-01-03'});
            const segment={registryMic:'XOSL',registryFigi:gap.figi,identityStatus:'reviewed_exchange_issuer_match',
                mic:'MERK',isin:'NO0010927288'};
            oslo.byId.set(gap.id,segment);
            oslo.reviewed='2026-01-04';
            """
            altered = audit._DIRECTORY_JS.replace(anchor, simulate + change + ";\n" + anchor)
            altered = altered.replace("return {status:'review',counts};",
                                      "return {status:'review',counts,mockAction:reviewGap(gap,registry,oslo).action};")
            with self.subTest(change=change), patch.object(audit, "_DIRECTORY_JS", altered):
                result = audit.directory_audit(score, queue)
                self.assertEqual(result["gapReview"]["mockAction"], "conflict" if change else "segment")

    def test_missing_reference_hides_decisions_without_erasing_coverage(self):
        import daily_price_coverage_v105 as audit
        from unittest.mock import patch
        score, queue = build(self.coverage, self.signals, self.health, self.rights,
                             grid=read("data/grid-listing-expansion-v1.json"))
        for bad in ("data/missing-fixture.json", "data/signals.json"):
            altered = audit._DIRECTORY_JS.replace("data/registry-isin-v1.json", bad)
            with self.subTest(bad=bad), patch.object(audit, "_DIRECTORY_JS", altered):
                d = audit.directory_audit(score, queue)
                self.assertEqual(d["status"], "reconciled")
                self.assertEqual(d["gapReview"], {"status": "unavailable"})
                self.assertTrue(all("review" not in r for r in queue["directoryRecovery"]["missing"]))

    def test_directory_audit_includes_ui_sources_without_changing_baseline(self):
        import daily_price_coverage_v105 as audit
        score, queue = build(self.coverage, self.signals, self.health, self.rights,
                             grid=read("data/grid-listing-expansion-v1.json"))
        before = copy.deepcopy(score)
        a = audit.directory_audit(score)
        self.assertEqual(score, before)
        self.assertEqual(queue["totalListings"], a["baseline"])
        self.assertEqual(a["listings"], a["baseline"] + a["gridAdded"] + a["onboarded"])
        self.assertEqual(a["scanned"], len(self.signals["companies"]))
        self.assertEqual(a["scanSelected"] + a["otherSelected"], a["dated"])
        self.assertEqual(a["scanRetained"] + a["otherRetained"], a["retained"])
        self.assertEqual(a["pricedCompanies"] + a["noPricedClass"], a["listed"])
        self.assertEqual(a["companies"], a["listed"] + a["unlisted"])
        self.assertEqual(a["missingOutsideScanner"] + a["missingInScannerAfterFallback"], a["missing"])
        self.assertTrue(all(isinstance(v, int) for v in a["sources"].values()))
        if a["scannedAt"] == "2026-12-28T17:58:57+00:00":
            self.assertEqual([a[k] for k in ("listings", "dated", "retained", "scanned",
                              "scanSelected", "scanMissing", "filledElsewhere", "listed",
                              "pricedCompanies", "unlisted")],
                             [560, 548, 318, 178, 173, 5, 2, 536, 525, 25])
            self.assertEqual(a["sources"]["Share class"], 8)
            self.assertEqual((a["missingInScannerAfterFallback"], a["missingOutsideScanner"]), (3, 9))

    def test_directory_recovery_uses_exact_listing_gaps_not_baseline_or_sibling_prices(self):
        import daily_price_coverage_v105 as audit
        score, queue = build(self.coverage, self.signals, self.health, self.rights,
                             grid=read("data/grid-listing-expansion-v1.json"))
        legacy = copy.deepcopy(queue)
        audit.attach_directory(score, queue)
        rec = queue.pop("directoryRecovery")
        self.assertEqual(queue, legacy)
        a = score["directory"]
        self.assertEqual(rec["status"], "reconciled")
        for key in ("generation", "scannedAt", "dated", "listings"):
            self.assertEqual(rec[key], a[key])
        self.assertNotIn("recovery", a)
        gaps = rec["missing"] + rec["excluded"]
        self.assertEqual(len(gaps), a["missing"])
        self.assertEqual(len(rec["retained"]), a["retained"])
        self.assertEqual(len(rec["scannerFallbacks"]), a["filledElsewhere"])
        self.assertEqual(sum(r["scanned"] for r in gaps), a["missingInScannerAfterFallback"])
        history = rec["history"]
        self.assertEqual(len(history["connected"]), score["summary"]["licensedHistory"])
        self.assertEqual(len(history["unknown"]), a["listings"]-a["baseline"])
        if a["scannedAt"] == "2026-12-29T23:59:44+00:00":
            self.assertEqual((legacy["unpricedQueue"], len(rec["missing"]), len(rec["excluded"])), (348,11,1))
            retired, = rec["excluded"]
            self.assertEqual((retired["id"],retired["reason"]), ("registry:XOSL:BBG000QBN055","delisted"))
            sibling, = [r for r in gaps if r["otherClassPriced"]]
            self.assertEqual(sibling["id"], "registry:XSTO:BBG000BC0YZ7")
            self.assertEqual(sibling["next"], "verify_listing_identity")
            self.assertEqual({r["mic"] for r in gaps if r.get("next")=="review_venue_source"},
                             {"NOTC","XWAR","XNGM","XIST"})
            self.assertIn("ELT.XWAR", history["unknown"])
            self.assertEqual(len(history["missing"]), 500)

    def test_recovery_rejects_mixed_claims_and_clears_stale_result(self):
        import daily_price_coverage_v105 as audit
        from unittest.mock import patch
        score, queue = build(self.coverage, self.signals, self.health, self.rights,
                             grid=read("data/grid-listing-expansion-v1.json"))
        for change in ("d.listing.records[1].id=d.listing.records[0].id",
                       "d.issuersV1.companies.find(r=>r.kind==='listed').mic='XZZZ'",
                       "d.issuersV1.companies.find(r=>r.kind==='listed').listingIds.pop()"):
            altered = audit._DIRECTORY_JS.replace("const a = priceScope(d);",change+"; const a = priceScope(d);")
            with self.subTest(change=change), patch.object(audit,"_DIRECTORY_JS",altered):
                with self.assertRaises(ValueError):
                    audit.directory_audit(score,queue)
        queue.update(generated="2020-01-01T00:00:00Z",directoryRecovery={"missing":[]})
        audit.attach_directory(score,queue)
        self.assertEqual(queue["directoryRecovery"],{"status":"unavailable"})
        self.assertEqual(score["directory"]["status"], "unavailable")

    def test_mixed_nordic_dates_keep_selected_observation_day(self):
        import daily_price_coverage_v105 as audit
        from unittest.mock import patch
        score, _ = build(self.coverage, self.signals, self.health, self.rights,
                         grid=read("data/grid-listing-expansion-v1.json"))
        sample = """
        // Isolate fifteen Nordic listings outside the scanner and A/B feed.
        for (const k of ['ms','en','us','no','as','ca','hr','ni','cb']) d[k].rows=[];
        d.cb.retained=[];
        d.context.shareClasses=[];
        d.no.session='2026-12-28';
        const scanIds=new Set(d.signals.companies.map(c=>c.ticker));
        const pool=universe(d).filter(u=>!scanIds.has(u.id));
        for (const [mic,currency,date,n] of [['XSTO','SEK','2026-12-28',10],['XHEL','EUR','2026-12-23',5]]) {
            for (const r of pool.filter(u=>u.mic===mic).slice(0,n))
                d.no.rows.push({listingId:r.id,mic,currency,date,close:1});
        }
        """
        altered = audit._DIRECTORY_JS.replace("const a = priceScope(d);", sample + "const a = priceScope(d);")
        with patch.object(audit, "_DIRECTORY_JS", altered):
            a = audit.directory_audit(score)
        self.assertEqual(a["otherSelected"], 15)
        self.assertEqual(a["sourceDates"]["EODHD"], {"2026-12-28": 10, "2026-12-23": 5})
        self.assertEqual(a["otherRetained"], 0)

    def test_directory_audit_refuses_mixed_inputs(self):
        import daily_price_coverage_v105 as audit
        from unittest.mock import patch
        score, _ = build(self.coverage, self.signals, self.health, self.rights,
                         grid=read("data/grid-listing-expansion-v1.json"))
        with self.assertRaises(ValueError):
            audit.directory_audit(dict(score, generated="2000-01-01T00:00:00Z"))
        with patch.object(audit, "directory_audit", side_effect=ValueError("fixture")):
            audit.attach_directory(score)
        self.assertEqual(score["directory"]["status"], "unavailable")
        self.assertNotIn("dated", score["directory"])
        self.assertEqual(score["summary"]["listings"], len(self.coverage["records"]))
        for change in ("d.onboard.signed=false", "d.issuersV1.generation++",
                       "d.context.generated='bad'", "delete d.cb",
                       "d.watch.tickers.pop()", "d.signals.companies.pop()"):
            altered = audit._DIRECTORY_JS.replace("const a = priceScope(d);",
                                                   change + "; const a = priceScope(d);")
            with self.subTest(change=change), patch.object(audit, "_DIRECTORY_JS", altered):
                with self.assertRaises(ValueError):
                    audit.directory_audit(score)

    @classmethod
    def setUpClass(cls):
        cls.coverage = read("data/listing-coverage-v1.json")
        cls.signals = read("data/signals.json")
        cls.health = read("data/source-health.json")
        cls.rights = read("scripts/source_entitlements_v102.json")

    def make(self, coverage=None, signals=None, health=None, rights=None):
        return build(coverage or self.coverage, signals or self.signals,
                     health or self.health, rights or self.rights)

    def test_separate_directory_and_scanner(self):
        grid=read("data/grid-listing-expansion-v1.json")
        def report():
            return build(self.coverage,self.signals,self.health,self.rights,grid=grid)
        score,queue=report()
        p=score["populations"]
        self.assertEqual(queue["totalListings"],score["summary"]["listings"])
        self.assertEqual(p["scanner"],len(self.signals["companies"]))
        self.assertEqual(p["expandedDirectory"],queue["totalListings"]+len(grid["records"])+p["onboardingExcluded"])
        self.assertIsNone(self.make()[0]["populations"]["expandedDirectory"])
        if self.signals["generated"]=="2026-12-28T13:11:25+00:00":
            self.assertEqual(p,dict(scanner=178,scannerInBaseline=139,onboardingExcluded=39,
                                    scannerRetained=3,scannerUnavailable=5,gridAdditions=21,expandedDirectory=560))
        grid["records"][0]["id"]=self.coverage["records"][0]["id"]
        with self.assertRaises(ValueError):report()
        grid=read("data/grid-listing-expansion-v1.json")
        grid["baselineCount"]+=1
        with self.assertRaises(ValueError):report()

    def test_reject_unmatched_additions_or_method(self):
        bad=copy.deepcopy(self.coverage)
        bad["onboardingExcluded"]=["not-in-scan"]
        with self.assertRaises(ValueError):self.make(coverage=bad)
        with self.assertRaises(ValueError):self.make(signals=dict(self.signals,venueCalendar="unsupported"))
        with self.assertRaises(ValueError):self.make(health=dict(self.health,latestScan="another scan"))

    def test_published_venue_scan_replays_all_observations(self):
        import price_freshness as f
        original=self.health["priceFreshness"]
        if original.get("basis")!=f.SESSION_BASIS:
            self.assertIn("Legacy UTC",self.make()[0]["comparisonMethod"])
            return
        at=datetime.fromisoformat(self.signals["generated"].replace("Z","+00:00"))
        replay=f.coverage(self.signals,{"tickers":self.signals["companies"]},{},at)
        self.assertEqual(replay["equities"],original["equities"])
        self.assertEqual(replay["comparisonDate"],original["comparisonDate"])
        if self.signals["generated"]=="2026-12-28T14:12:19+00:00":
            self.assertEqual(replay["equities"],dict(comparable=0,older=15,no_volume=1,unconfirmed=157,unavailable=5))

    def test_daily_audit_preserves_published_calendar_and_rejects_unknowns(self):
        import price_freshness as f
        at=datetime.fromisoformat(self.signals["generated"].replace("Z","+00:00"))
        for version in (f.DECEMBER_VERSION,f.CALENDAR_VERSION):
            snap=dict(self.signals,venueCalendar=version)
            ph=f.coverage(snap,{"tickers":snap["companies"]},{},at)
            score,_=self.make(signals=snap,health={"priceFreshness":ph})
            self.assertEqual(score["calendarVersion"],version)
            self.assertEqual("January 2027" in score["comparisonMethod"],version==f.CALENDAR_VERSION)
            for bad in (None, "unknown", True, "cash-dec2026-v2", []):
                with self.assertRaises(ValueError):
                    self.make(signals=dict(snap,venueCalendar=bad),health={"priceFreshness":dict(ph,calendarVersion=bad)})
            other=f.DECEMBER_VERSION if version==f.CALENDAR_VERSION else f.CALENDAR_VERSION
            with self.assertRaises(ValueError):
                self.make(signals=snap,health={"priceFreshness":dict(ph,calendarVersion=other)})

    def test_replay_methods_and_mixed_sessions(self):
        import price_freshness as f
        at=datetime.fromisoformat(self.signals["generated"].replace("Z","+00:00"))
        snap=dict(self.signals)
        snap.pop("venueCalendar",None)
        snap.setdefault("priceDiagnostics",{})
        for mode in ("legacy","weekday","calendar"):
            if mode=="calendar":
                if not hasattr(f,"CALENDAR_VERSION"):continue
                snap["venueCalendar"]=f.CALENDAR_VERSION
            if mode=="legacy":
                from collections import Counter
                target=f.comparison_date(at)
                counts=Counter(f.price_quality(r,target) for r in snap["companies"])
                ph=dict(comparisonDate=target,equities={k:counts[k] for k in self.health["priceFreshness"]["equities"]})
            else:
                ph=f.coverage(snap,{"tickers":snap["companies"]},{},at)
            score,_=self.make(signals=snap,health={"priceFreshness":ph})
            self.assertIn({"calendar":"exceptions","weekday":"weekdays","legacy":"Legacy UTC"}[mode],score["comparisonMethod"])
            if snap["generated"]=="2026-12-28T13:11:25+00:00":
                self.assertEqual(score["comparisonDate"],"2026-12-23" if mode=="calendar" else "2026-12-25")

    def test_all_500_listings_and_venue_totals_are_reconciled(self):
        score, queue = self.make()
        original = self.coverage["summary"]
        s = score["summary"]
        self.assertEqual(s["listings"], len(self.coverage["records"]))
        self.assertGreaterEqual(s["listings"], 500)
        self.assertEqual(s["datedPrice"], original["priced"])
        self.assertEqual(s["missingPrice"], original["missingPrice"])
        self.assertEqual(s["listings"], s["datedPrice"] + s["missingPrice"])
        self.assertEqual(sum(v["listings"] for v in score["byVenue"]), s["listings"])
        self.assertEqual(sum(v["missingPrice"] for v in score["byVenue"]), s["missingPrice"])
        self.assertEqual(len({v["venue"] for v in score["byVenue"]}), len(score["byVenue"]))
        self.assertEqual(queue["totalListings"], s["listings"])
        self.assertEqual(queue["unpricedQueue"], s["missingPrice"])

    def test_heuristic_session_quality_is_not_certified_exchange_eod(self):
        score, queue = self.make()
        self.assertEqual(score["comparisonDate"], self.health["priceFreshness"]["comparisonDate"])
        from price_freshness import SESSION_BASIS, completed_quality, price_quality
        from datetime import datetime
        at = datetime.fromisoformat(self.signals["generated"].replace("Z","+00:00"))
        classify = completed_quality if self.health["priceFreshness"].get("basis")==SESSION_BASIS else None
        quotes = {r.get("ticker"): r for r in self.signals["companies"]}
        onboarded = sum((classify(quotes.get(t), score["comparisonDate"], at) if classify else
                         price_quality(quotes.get(t), score["comparisonDate"])) == "comparable"
                        for t in self.coverage.get("onboardingExcluded") or [])
        self.assertEqual(score["summary"]["monitoredComparableHeuristic"],
                         self.health["priceFreshness"]["equities"]["comparable"] - onboarded)
        self.assertIsNone(score["summary"]["exchangeCertifiedDailyQuotes"])
        self.assertEqual(score["summary"]["rightsClearedCandidateProducts"] if
                         "rightsClearedCandidateProducts" in score["summary"] else
                         score["summary"]["registryAuthorizedCandidateProducts"], 0)
        self.assertIn("not proof of an exchange-certified", score["notice"])
        self.assertGreaterEqual(len(queue["candidates"]), score["summary"]["missingPrice"],
                                "All missing-price listings must remain in the recovery queue")

    def test_pair_price_only_never_becomes_a_qualified_daily_quote(self):
        score, queue = self.make()
        pair = [r for r in self.coverage["records"] if r["priceStatus"] == "pair_observation"]
        self.assertEqual(score["summary"]["pairOnly"], len(pair))
        records = {r["id"]: r for r in queue["candidates"]}
        for p in pair:
            self.assertIn("pair_reference_not_daily_series", records[p["id"]]["reasons"])
            self.assertTrue(records[p["id"]]["needsDailyVerification"])
            self.assertFalse(records[p["id"]]["needsSourcePrice"])

    def test_no_quote_is_requested_and_faster_scan_workflow_stays(self):
        scan = (ROOT / ".github/workflows/scan.yml").read_text(encoding="utf-8")
        heatmap = (ROOT / "v4.js").read_text(encoding="utf-8")
        self.assertIn('cron: "5 6-17 * * 1-5"', scan)
        self.assertIn('cron: "20 22 * * 1-5"', scan)
        self.assertIn("python scripts/scan.py", scan)
        self.assertIn("sw-ws-heatmap", heatmap)
        self.assertIn("sw-overview-chart", heatmap)
        self.assertIn("sw-heat-cell", heatmap)
        score, queue = self.make()
        self.assertIn("No automated vendor queries", queue["notice"])
        self.assertIn("do not alter the existing heatmap", score["notice"])

    def test_first_licensed_price_counts_without_history_or_scanner_return(self):
        changed=copy.deepcopy(self.coverage)
        row=next(r for r in changed["records"] if r["group"]!="monitored" and r["priceStatus"]=="missing")
        row["priceStatus"]="licensed_eod"
        row["priceDate"]=self.health["priceFreshness"]["comparisonDate"]
        changed["summary"]["priced"]+=1
        changed["summary"]["missingPrice"]-=1
        score,queue=self.make(coverage=changed)
        self.assertEqual(score["summary"]["datedPrice"],self.coverage["summary"]["priced"]+1)
        self.assertEqual(score["summary"]["licensedEod"],1)
        entry=next(r for r in queue["candidates"] if r["id"]==row["id"])
        self.assertFalse(entry["needsSourcePrice"])
        self.assertFalse(entry["needsDailyVerification"])

    def test_rejects_mismatched_snapshot_and_missing_security(self):
        bad = copy.deepcopy(self.coverage)
        bad["records"] = bad["records"][1:]
        with self.assertRaisesRegex(ValueError, "directory total"):
            self.make(coverage=bad)
        bad = copy.deepcopy(self.coverage)
        bad["records"].append(copy.deepcopy(bad["records"][0]))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.make(coverage=bad)
        bad = copy.deepcopy(self.coverage)
        bad["generated"] = "2026-11-19T10:00:00Z"
        with self.assertRaisesRegex(ValueError, "exact same"):
            self.make(coverage=bad)
        bad_health = copy.deepcopy(self.health)
        bad_health["priceFreshness"]["comparisonDate"] = "2026-11-19"
        with self.assertRaisesRegex(ValueError, "differs"):
            self.make(health=bad_health)

    def test_rejects_future_and_fabricated_price_dates(self):
        i = next(i for i, r in enumerate(self.coverage["records"])
                 if r["priceStatus"] != "missing")
        bad = copy.deepcopy(self.coverage)
        bad["records"][i]["priceDate"] = "2999-12-31"
        with self.assertRaisesRegex(ValueError, "Future"):
            self.make(coverage=bad)
        bad = copy.deepcopy(self.coverage)
        bad["records"][i]["priceDate"] = None
        with self.assertRaisesRegex(ValueError, "contradiction"):
            self.make(coverage=bad)

    def test_source_heurstic_count_cannot_be_falsified(self):
        bad = copy.deepcopy(self.health)
        bad["priceFreshness"]["equities"]["comparable"] += 1
        with self.assertRaisesRegex(ValueError, "disagrees"):
            self.make(health=bad)
        bad = copy.deepcopy(self.rights)
        bad["sources"][0]["permissions"]["publicDisplay"] = True
        with self.assertRaises(ValueError):
            self.make(rights=bad)

    def test_recovery_queue_is_priority_sorted_and_no_unsupported_history(self):
        score, queue = self.make()
        rows = queue["candidates"]
        keys = [r["id"] for r in rows]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(score["summary"]["licensedHistory"], self.coverage["summary"]["licensedHistory"])
        self.assertEqual(score["summary"]["historyMissing"],
                         score["summary"]["listings"] - score["summary"]["licensedHistory"])
        if any(x["needsSourcePrice"] for x in rows):
            self.assertTrue(rows[0]["needsSourcePrice"])
        self.assertTrue(all(r["lastSavedDate"] is None for r in rows if r["needsSourcePrice"]))


if __name__ == "__main__":
    unittest.main()
