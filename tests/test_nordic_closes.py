import os
import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import nordic_closes as N  # noqa: E402

TODAY = date(2026, 12, 21)
LIST = [{"Code": "HAKI-B", "Isin": "SE0000122657", "Currency": "SEK"},
        {"Code": "DUP1", "Isin": "SE0005497732", "Currency": "SEK"},
        {"Code": "DUP2", "Isin": "SE0005497732", "Currency": "SEK"},
        {"Code": "OTHER", "Isin": None, "Currency": "SEK"}]
BARS = [{"date": "2026-12-17", "open": 10, "high": 11, "low": 9.5, "close": 10.0, "volume": 5},
        {"date": "2026-12-18", "open": 10, "high": 11, "low": 10, "close": 10.5, "volume": 7},
        {"date": "2026-12-19", "open": 1, "high": 1, "low": 1, "close": 0}]


def want(*pairs):
    return [{"listingId": lid, "mic": "XSTO", "isin": isin, "exchange": "ST", "currency": "SEK"} for lid, isin in pairs]


def cache(targets):
    return {"exchanges": {"ST": TODAY.isoformat()},
            "symbols": {t["listingId"]: {"code": t["listingId"].upper()+".ST", "isin": t["isin"],
                                         "matched": TODAY.isoformat(), "mic": t["mic"], "currency": t["currency"]}
                        for t in targets}}


def saved(t):
    return {k:t[k] for k in ("listingId", "mic", "isin", "currency")} | BARS[1] | {"symbol":t["listingId"].upper()+".ST"}


class Targets(unittest.TestCase):
    def test_isin_from_registry_and_filters(self):
        inv = {"registry:XSTO:A": {"mic": "XSTO"}, "registry:XHEL:B": {"mic": "XHEL", "isin": "FI4000490875"},
               "registry:XSTO:C": {"mic": "XSTO"}, "X": {"mic": "XSTO", "isin": "SE0000000001"}}
        t = N.targets(inv, {"registry:XSTO:A": {"isin": "SE0000122657"}}, priced={"X"})
        self.assertEqual([(x["listingId"], x["exchange"], x["currency"]) for x in t],
                         [("registry:XHEL:B", "HE", "EUR"), ("registry:XSTO:A", "ST", "SEK")])


class Match(unittest.TestCase):
    def test_unique_isin_only(self):
        m = N.match(LIST, want(("a", "SE0000122657"), ("b", "SE0005497732")), "ST")
        self.assertEqual(m, {"a": "HAKI-B.ST"})


class Run(unittest.TestCase):
    def test_list_then_bars_and_rotation(self):
        lists, bars = [], []
        w = want(("a", "SE0000122657"))
        rows, sym, stats = N.run(w, {}, None, "k", TODAY,
                                 get_list=lambda ex, k: lists.append(ex) or LIST,
                                 get_bars=lambda c, k, d: bars.append(c) or BARS, pause=0)
        self.assertEqual((lists, bars, stats["calls"]), (["ST"], ["HAKI-B.ST"], 2))
        r = rows[0]
        self.assertEqual((r["date"], r["close"], r["previous"]["close"], r["changePct"]), ("2026-12-18", 10.5, 10.0, 5.0))
        # Next run: symbol cached, list not refetched within a week.
        lists.clear()
        N.run(w, sym, {"rows": rows}, "k", TODAY, get_list=lambda ex, k: lists.append(ex) or LIST,
              get_bars=lambda c, k, d: BARS, pause=0)
        self.assertEqual(lists, [])

    def test_budget_and_oldest_first(self):
        w = want(*[("l%02d" % i, "SE%010d" % i) for i in range(25)])
        sym = cache(w)
        prev = {"rows": [saved(w[0])]}
        seen = []
        rows, _, stats = N.run(w, sym, prev, "k", TODAY, get_list=None,
                            get_bars=lambda c, k, d: seen.append(c) or BARS, pause=0)
        self.assertEqual(stats["calls"], N.CALL_BUDGET)
        self.assertNotIn("L00.ST", seen)  # freshest row waits its turn
        self.assertEqual(stats["skipped"]["l00"], "deferred")
        self.assertEqual(len(stats["skipped"]), len(w) - N.CALL_BUDGET)
        self.assertEqual(rows[0]["priceStatus"], "retained")

    def test_over_limit_stops_and_keeps_old_rows(self):
        w = want(("a", "SE0000122657"))
        sym = cache(w)
        prev = {"rows": [saved(w[0])]}

        def over(*_):
            raise N.OverLimit()
        rows, _, stats = N.run(w, sym, prev, "k", TODAY, get_list=None, get_bars=over, pause=0)
        self.assertEqual((stats["calls"], rows[0]["close"]), (1, 10.5))
        self.assertTrue(stats["stoppedEarly"])
        self.assertEqual((stats["skipped"]["a"], rows[0]["priceStatus"]), ("quota", "retained"))


class Guard(unittest.TestCase):
    def setUp(self):
        self.target = want(("a", "SE0000122657"))[0]
        self.saved = saved(self.target)
        self.sym = cache([self.target])

    def collect(self, *, sym=None, prior=None, bars=BARS, listing=None, target=None):
        def no_list(*args):
            self.fail("weekly list fetched early")
        return N.run([target or self.target], sym if sym is not None else self.sym,
                     {"rows": [self.saved if prior is None else prior]}, "k", TODAY,
                     get_list=no_list if listing is None else lambda *_: listing,
                     get_bars=lambda *_: bars, pause=0)

    def test_auroora_no_symbol_no_inferred_quote(self):
        target = N.targets({"registry:XHEL:BBG02101XZH0": {"mic": "XHEL", "isin": "FI4000586409"}}, {}, set())[0]
        lid = target["listingId"]
        wrong = [{"Code": "LOOKALIKE", "Isin": target["isin"], "Currency": "SEK"}]
        rows, symbols, stats = self.collect(target=target, sym={}, listing=wrong)
        self.assertEqual((rows, stats["calls"], stats["skipped"]), ([], 1, {lid: "no_symbol"}))
        rows, _, stats = self.collect(target=target, sym=symbols)
        self.assertEqual((rows, stats["calls"], stats["skipped"]), ([], 0, {lid: "awaiting_list"}))

    def test_cache_identity_and_legacy_evidence(self):
        for bad in ({"mic": "FNSE"}, {"exchange": "HE"}, {"currency": "EUR"}, {"code": "A.HE"},
                    {"code": "B.ST"}, {"code": "../A.ST"}, {"isin": "SE0005497732"},
                    {"matched": "2027-01-01"}):
            with self.subTest(bad=bad):
                sym = cache([self.target])
                sym["symbols"]["a"].update(bad)
                rows, new, stats = self.collect(sym=sym)
                self.assertEqual((rows, new["symbols"], stats["calls"]), ([], {}, 0))
        legacy = self.sym["symbols"]["a"]
        del legacy["currency"], legacy["mic"]
        self.assertEqual(self.collect()[2]["calls"], 1)
        self.assertEqual(self.collect(prior={})[2]["calls"], 0)

        for change in ({"listingId": "b"}, {"mic": "FNSE"}, {"currency": "EUR"},
                       {"isin": "SE0005497732"}, {"symbol": "B.ST"}):
            self.assertEqual(self.collect(prior=self.saved | change)[2]["calls"], 0)

    def test_future_exchange_check_cannot_suppress_revalidation(self):
        rows, new, stats = self.collect(sym={"exchanges": {"ST": "2027-01-01"}}, listing=LIST)
        self.assertEqual((stats["calls"], rows[0]["symbol"]), (2, "HAKI-B.ST"))
        self.assertEqual(new["exchanges"]["ST"], TODAY.isoformat())

    def test_boolean_ohlc_invalid_even_if_in_range(self):
        for field in ("open", "high", "low", "close"):
            bar = dict(BARS[1], open=1, high=1, low=1, close=1)
            bar[field] = True
            self.assertEqual(N.parse([bar], TODAY), [])

    def test_unusable_list_retains_cached_prices_and_retries(self):
        for listing in ([], [{}], {"error": 1}, [{"Code": "?", "Currency": "EUR", "Isin": "SE0000122657"}]):
            rows, new, stats = N.run([self.target, *want(("b", "SE0000191090"))], dict(self.sym, exchanges={}),
                                     {"rows": [self.saved]}, "k", TODAY, get_list=lambda *_: listing,
                                     get_bars=None, pause=0)
            self.assertEqual((rows, new["symbols"]), ([self.saved | {"priceStatus": "retained"}], self.sym["symbols"]))
            self.assertEqual((stats["calls"], stats["skipped"]["b"], new["exchanges"]), (1, "list_failed", {}))

    def test_failed_calls_count_toward_hard_limit(self):
        w = want(*[("l%02d" % i, "SE%010d" % i) for i in range(25)])
        bars = mock.Mock(side_effect=ValueError("error"))
        rows, _, stats = N.run(w, cache(w), {}, "k", TODAY, get_list=None, get_bars=bars, pause=0)
        self.assertEqual((rows, stats["calls"], bars.call_count, len(stats["failed"])), ([], 18, 18, 18))
        self.assertEqual(list(stats["skipped"].values()).count("deferred"), 7)
        self.assertTrue(stats["stoppedEarly"])

    def test_ambiguous_list_invalidates_cached_match(self):
        for dup in ({"Code":"NEW", "Currency":"SEK", "Isin":self.target["isin"]},
                    {"Code":"A", "Currency":"SEK", "Isin":"SE0005497732"}):
            listing = [{"Code":"A", "Currency":"SEK", "Isin":self.target["isin"]}, dup]
            want_more = [self.target, *want(("b", "SE0000191090"))]
            rows, new, stats = N.run(want_more, dict(self.sym, exchanges={}), {"rows":[self.saved]}, "k", TODAY,
                                     get_list=lambda *_: listing, get_bars=None, pause=0)
            self.assertEqual((rows, new["symbols"], stats["skipped"]["a"]), ([], {}, "ambiguous"))

    def test_mismatch_and_expiry_do_not_survive_skips(self):
        for patch in ({"date":"2026-11-20"}, {"date":"2026-12-22"}, {"date":"invalid"},
                      {"currency":"EUR"}, {"isin":"SE0005497732"}, {"symbol":"B.ST"}, {"mic":"FNSE"}):
            with self.subTest(patch=patch):
                self.assertEqual(self.collect(prior=self.saved | patch, bars=[])[0], [])

    def test_regression_keeps_newer_dated_price(self):
        rows, _, stats = self.collect(bars=BARS[:1])
        self.assertEqual(rows, [self.saved | {"priceStatus": "retained"}])
        self.assertEqual(stats["skipped"], {"a": "older_close"})
        self.assertEqual((stats["refreshed"], stats["retained"]), (0, 1))
        self.assertEqual(N.document(rows, datetime.now(timezone.utc))["coverage"]["retained"], 1)

    def test_refresh_clears_retained_and_dates_do_not_duplicate(self):
        rows, _, stats = self.collect(prior=self.saved | {"priceStatus":"retained"}, bars=BARS+BARS)
        self.assertNotIn("priceStatus", rows[0])
        self.assertEqual((stats["refreshed"], rows[0]["changePct"]), (1, 5))
        conflict = BARS + [dict(BARS[1], close=10.4)]
        self.assertEqual(self.collect(bars=conflict)[2]["refreshed"], 0)

    def test_failed_or_quota_list_counts_and_stops_before_bars(self):
        for error, reason in [(N.OverLimit(), "quota"), (ValueError(), "list_failed")]:
            def fail(*args):
                raise error
            rows, _, stats = N.run([self.target, *want(("b", "SE0000191090"))], dict(self.sym, exchanges={}),
                                   {"rows":[self.saved]}, "k", TODAY, get_list=fail, get_bars=None, pause=0)
            self.assertEqual((stats["calls"], stats["stoppedEarly"]), (1, True))
            self.assertEqual(stats["skipped"], {"a":"deferred", "b":reason})
            self.assertEqual(rows[0]["priceStatus"], "retained")

    def test_stale_and_future_bars_cannot_refresh(self):
        for day in ("2026-11-20", "2026-12-22", "not a date"):
            rows, _, stats = self.collect(bars=[dict(BARS[1], date=day)])
            self.assertEqual(stats["skipped"], {"a":"no_bars"})
            self.assertEqual(rows[0]["priceStatus"], "retained")

    def test_inventory_and_registry_must_agree(self):
        base = {"mic":"XSTO", "isin":"SE0000122657"}
        for reg in ({"currency":"EUR"}, {"registryMic":"FNSE"}, {"isin":"SE0005497732"}):
            self.assertEqual(N.targets({"a":base}, {"a":reg}, set()), [])


class Key(unittest.TestCase):
    def test_no_empty_overwrite(self):
        with mock.patch.dict(os.environ, {"STOCKWATCH_EODHD_API_KEY": "fixture"}), \
                mock.patch.object(sys, "argv", ["x", "--write"]), \
                mock.patch.object(N, "OUT") as out, mock.patch.object(N, "SYMBOLS") as symbols, \
                mock.patch("cboe_public.tracked", return_value={}) as tracked, \
                mock.patch("registry_isin.isin_map", return_value={}), \
                mock.patch("us_closes.priced_elsewhere", return_value=set()), \
                mock.patch.object(N.urllib.request, "urlopen", side_effect=AssertionError("network forbidden")):
            out.exists.return_value = True
            out.read_text.return_value = '{"rows":[{"listingId":"prior"}]}'
            symbols.exists.return_value = False
            N.main()
            symbols.write_text.assert_not_called()
            tracked.return_value = {"a": {"mic": "XSTO", "isin": "SE0000122657"}}
            with mock.patch.object(N, "fetch_list"), mock.patch.object(N, "_get", return_value=[{}]):
                N.main()
            out.write_text.assert_not_called()

    def test_quota_status_codes_stop(self):
        for code in (402, 429):
            error = N.urllib.error.HTTPError("https://example.invalid", code, "", {}, None)
            with mock.patch.object(N.urllib.request, "urlopen", side_effect=error):
                with self.assertRaises(N.OverLimit):
                    N.fetch_bars("X.ST", "SECRET", TODAY)

    def test_no_key_does_nothing(self):
        with mock.patch.dict(os.environ, {"STOCKWATCH_EODHD_API_KEY": ""}), mock.patch.object(sys, "argv", ["x", "--write"]), \
                mock.patch.object(N, "run") as r:
            N.main()
            r.assert_not_called()

    def test_errors_never_carry_the_url(self):
        import urllib.error
        err = urllib.error.HTTPError("https://eodhd.com/api/eod/X?api_token=SECRET", 404, "nf", {}, None)
        with mock.patch.object(N.urllib.request, "urlopen", side_effect=err):
            with self.assertRaises(ValueError) as cm:
                N.fetch_bars("X.ST", "SECRET", TODAY)
        self.assertNotIn("SECRET", str(cm.exception))
        self.assertIsNone(cm.exception.__cause__)


class Recovery(unittest.TestCase):
    def overdue(self, count):
        return [dict(t, recoveryAfter="2026-12-16", through="2026-12-21") for t in
                want(*[("l%02d" % i, "SE%010d" % i) for i in range(count)])]

    def test_missing_first_and_no_repeat_on_same_day(self):
        from datetime import timedelta
        targets = self.overdue(30) + want(("z", "SE0000122657"))
        requests = []
        def execute(day, symbols):
            return N.run(targets, symbols, None, "k", day, get_list=None,
                         get_bars=lambda code, *_: requests.append(code) or [], pause=0)
        _, checked, stats = execute(TODAY, cache(targets))
        self.assertEqual((requests[0], len(set(requests)), stats["calls"]), ("Z.ST", N.CALL_BUDGET, N.CALL_BUDGET))
        self.assertEqual(execute(TODAY, checked)[2]["calls"], 0)
        execute(TODAY + timedelta(days=1), checked)
        self.assertEqual(len(set(requests)), len(targets))

    def test_failed_recovery_list_cannot_block_unpriced_listing(self):
        targets = self.overdue(1) + want(("z", "SE0000122657"))
        symbols = dict(cache(targets[1:]), exchanges={})
        fetched = []
        def limited(*_):
            raise N.OverLimit()
        rows, _, stats = N.run(targets, symbols, None, "k", TODAY, get_list=limited,
                                get_bars=lambda code, *_: fetched.append(code) or BARS, pause=0)
        self.assertEqual((fetched, stats["calls"], len(rows)), (["Z.ST"], 2, 1))
        self.assertEqual(stats["skipped"], {"l00": "quota"})

    def test_partial_list_holds_prior_without_refreshing_unknown_code(self):
        targets = want(("z", "SE0005497732"), ("x", "SE0000191090"))
        symbols = dict(cache(targets[:1]), exchanges={})
        prior = saved(targets[0])
        rows, table, stats = N.run(targets, symbols, {"rows": [prior]}, "k", TODAY,
                                   lambda *_: LIST[:1], None, 0)
        self.assertEqual(rows, [dict(prior, priceStatus="retained")])
        self.assertEqual((stats["calls"], stats["matched"]), (1, 0))
        self.assertEqual(N.run(targets, table, {"rows": rows}, "k", TODAY, None, None, 0)[0], rows)

    def test_no_late_list_if_budget_exhausted(self):
        targets = self.overdue(1) + want(("z", "SE0000122657"))
        symbols = dict(cache(targets[1:]), exchanges={}, callDate=TODAY.isoformat(), calls=N.CALL_BUDGET-1)
        rows, updated, stats = N.run(targets, symbols, None, "k", TODAY, get_list=None,
                                      get_bars=lambda *_: BARS, pause=0)
        self.assertEqual((rows[0]["listingId"], updated["calls"], stats["calls"]), ("z", N.CALL_BUDGET, 1))

    def test_recovery_duplicate_codes_and_stale_dates_rejected(self):
        targets = self.overdue(2)
        symbols = cache(targets)
        symbols["symbols"]["l01"]["code"] = "L00.ST"
        self.assertEqual(N.run(targets, symbols, None, "k", TODAY, None, None, 0)[2]["calls"], 0)
        for day in ("2026-12-16", "2026-12-19", "2026-12-24", "2026-12-28"):
            targets[0]["through"] = "2026-12-23"
            rows, _, _ = N.run(targets[:1], cache(targets), None, "k", date(2026, 12, 28),
                                None, lambda *_: [dict(BARS[1], date=day)], 0)
            self.assertEqual(rows, [])

    def test_saved_newer_close_survives_conflict_and_skip(self):
        targets = self.overdue(1)
        prior = saved(targets[0])
        for bars in (BARS[:1], [dict(BARS[1], close=10.1)], []):
            rows, _, stats = N.run(targets, cache(targets), {"rows": [prior]}, "k", TODAY,
                                    None, lambda *_: bars, 0)
            self.assertEqual(rows, [dict(prior, priceStatus="retained")])
            self.assertEqual(stats["refreshed"], 0)
        targets[0]["through"] = prior["date"]
        self.assertEqual(N.run(targets, cache(targets), {"rows": [prior]}, "k", TODAY,
                               None, None, 0)[2]["calls"], 0)


class Revalidation(unittest.TestCase):
    def setUp(self):
        self.main, self.spare = want(("a", "SE0000122657"), ("b", "SE0005497732"))
        self.spare.update(recoveryAfter="2026-12-16", through="2026-12-21")
        self.targets = [self.main, self.spare]
        self.prior = {"rows": [saved(self.main)]}

    def run_list(self, listing):
        symbols = dict(cache([self.main]), exchanges={})
        calls = []
        result = N.run(self.targets, symbols, self.prior, "k", TODAY,
                       lambda *_: listing, lambda code, *_: calls.append(code) or BARS, 0)
        self.assertEqual(calls, ["A.ST"])
        return result

    def test_spare_exchange_list_reassigns_already_used_primary_code(self):
        transfer = {"Code": "A", "Isin": self.spare["isin"], "Currency": "SEK"}
        rows, table, stats = self.run_list([transfer])
        self.assertEqual((rows, stats["refreshed"], stats["revoked"]), ([], 0, ["a"]))
        self.assertNotIn("a", table["symbols"])
        self.assertEqual(table["symbols"]["b"]["code"], "A.ST")
        self.assertEqual(N.run(self.targets, table, None, "k", TODAY, None, None, 0)[2]["calls"], 0)

    def test_spare_roster_rejects_conflicting_or_changed_code(self):
        a = {"Code": "A", "Isin": self.main["isin"], "Currency": "SEK"}
        for listing in ([a, dict(a, Isin=self.spare["isin"])], [dict(a, Currency="EUR")],
                        [dict(a, Code="NEW")], [a, dict(a, Code="SECOND")]):
            with self.subTest(listing=listing):
                rows, _, stats = self.run_list(listing)
                self.assertEqual((rows, stats["refreshed"]), ([], 0))
        rows, _, stats = self.run_list([a])
        self.assertEqual((len(rows), stats["refreshed"], stats["revoked"]), (1, 1, []))

    def test_unconfirmed_only_quota_persists_across_same_day_retry(self):
        symbols = dict(cache([self.main]), exchanges={})
        symbols["symbols"]["a"]["unconfirmed"] = True
        listing = mock.Mock(side_effect=N.OverLimit())
        _, table, stats = N.run([self.main], symbols, self.prior, "k", TODAY, listing, None, 0)
        self.assertEqual((stats["calls"], table["quotaBlocked"]), (1, True))
        _, table, stats = N.run([self.main], table, self.prior, "k", TODAY, listing, None, 0)
        self.assertEqual((listing.call_count, stats["calls"], table["quotaBlocked"]), (1, 0, True))
        N.run([self.main], table, self.prior, "k", date(2026,12,22), listing, None, 0)
        self.assertEqual(listing.call_count, 2)

    def test_empty_document_only_when_prior_was_explicitly_revoked(self):
        import json
        for listing, should_write in (([], False), ([dict(LIST[0], Code="A", Isin=self.spare["isin"])], True)):
            if listing:
                result = self.run_list(listing)
            else:
                result = N.run(self.targets, {}, self.prior, "k", TODAY, lambda *_: [], None, 0)
                self.assertEqual(result[0], [])
            with mock.patch.dict(os.environ, {"STOCKWATCH_EODHD_API_KEY":"fixture"}), \
                    mock.patch.object(sys, "argv", ["x", "--write"]), \
                    mock.patch.object(N, "OUT") as out, mock.patch.object(N, "SYMBOLS") as symbols, \
                    mock.patch("cboe_public.tracked", return_value={}), \
                    mock.patch("registry_isin.isin_map", return_value={}), \
                    mock.patch("us_closes.priced_elsewhere", return_value=set()), \
                    mock.patch.object(N, "planned_targets", return_value=self.targets), \
                    mock.patch.object(N, "run", return_value=result):
                symbols.exists.return_value = False
                out.exists.return_value = True
                out.read_text.return_value = json.dumps(self.prior)
                N.main()
                self.assertEqual(out.write_text.called, should_write)
                if should_write:
                    self.assertEqual(json.loads(out.write_text.call_args.args[0])["rows"], [])


class PrivateSymbolReviewTests(unittest.TestCase):
    def setUp(self):
        self.lead = dict(listingId="registry:XHEL:BBG02101XZH0", figi="BBG02101XZH0",
                         mic="XHEL", isin="FI4000586409", currency="EUR")
        self.entry = dict(mic="XHEL", isin=self.lead["isin"], currency="EUR",
                          matched=TODAY.isoformat(), code="EXAMPLE.HE")
        self.cache = dict(schemaVersion=1, source="EODHD exchange symbol lists, matched by ISIN",
                          exchanges={"HE": TODAY.isoformat()},
                          symbols={self.lead["listingId"]: self.entry})

    def test_no_replacement_from_a_reference_or_reused_provider_symbol(self):
        review = N._review_cached_symbol
        self.assertEqual(review(self.lead, self.cache, TODAY), "symbol_matched")
        self.assertEqual(review(self.lead | {"symbol": "OTHER.HE"}, self.cache, TODAY), "symbol_conflict")
        for change in (dict(code="EXAMPLE.ST"), dict(unconfirmed=True), dict(mic="FNFI"),
                       dict(currency="SEK"), dict(matched="2026-12-20"), dict(figi="BBG000BC0YZ7"),
                       dict(shareClass="B"), dict(isin="SE0016589170")):
            self.cache["symbols"][self.lead["listingId"]] = self.entry | change
            self.assertEqual(review(self.lead, self.cache, TODAY), "symbol_conflict", change)
        self.cache["symbols"][self.lead["listingId"]] = self.entry
        for change in (dict(code="OTHER.HE"), dict(isin="SE0016589170")):
            self.cache["symbols"]["other"] = self.entry | change
            self.assertEqual(review(self.lead, self.cache, TODAY), "ambiguous_symbol")

    def test_no_symbol_or_outdated_list(self):
        self.cache["symbols"].clear()
        self.assertEqual(N._review_cached_symbol(self.lead, self.cache, TODAY), "no_confirmed_symbol")
        for stamp in (None, "2026-12-22", "2026-12-14"):
            self.cache["exchanges"]["HE"] = stamp
            self.assertEqual(N._review_cached_symbol(self.lead, self.cache, TODAY), "list_review_due")

    def test_missing_or_ambiguous_evidence_is_not_a_match(self):
        for text in ('{"records":[],"records":[]}', '{', '{}'):
            with mock.patch.object(Path, "read_text", return_value=text):
                row, = N.review_symbol_leads([self.lead], TODAY)
                self.assertEqual(row["identity"], "missing_snapshot")
                self.assertEqual(row["symbol"], "identity_required")
        with mock.patch.object(Path, "read_text", side_effect=FileNotFoundError):
            row, = N.review_symbol_leads([self.lead], TODAY)
            self.assertEqual(row["identity"], "missing_snapshot")
        self.cache["source"] = "reference ticker"
        self.assertEqual(N._review_cached_symbol(self.lead, self.cache, TODAY), "missing_snapshot")

    def test_in_memory_evidence_never_issues_a_provider_grant(self):
        import json
        # All documents are synthetic, including the hypothetical provider symbol.
        lead = self.lead
        head = dict(schemaVersion=1, generated="2026-12-21T00:00:00Z")
        listing = dict(id=lead["listingId"], figi=lead["figi"], mic="XHEL", name="Example",
                       identityStatus="figi_and_mic", isin=None)
        ref = dict(listingId=lead["listingId"], registryName="Example", figi=lead["figi"],
                   registryMic="XHEL", checkedAt="2026-12-20", status="unresolved")
        docs = [dict(head, records=[listing]), dict(head, records=[ref]), self.cache]
        notice = dict(url="https://www.nasdaq.com/press-release/example", checkedAt=TODAY.isoformat(),
                      published="2026-12-18", isin=lead["isin"], mic="XHEL", ticker="EXAMPLE")
        reply = dict(figi=lead["figi"], ticker="EXAMPLE", name="Example", marketSector="Equity", exchCode="FH")
        job = dict(idValue=lead["isin"], idType="ID_ISIN", currency="EUR", micCode="XHEL", marketSecDes="Equity")
        proof = dict(notice=notice, lookup=dict(url="https://api.openfigi.com/v3/mapping",
                                               request=job, data=[reply], checkedAt=TODAY.isoformat()))

        def check(leads, evidence):
            with mock.patch.object(Path, "read_text", side_effect=list(map(json.dumps, docs))), \
                    mock.patch("urllib.request.urlopen", side_effect=AssertionError):
                return N.review_symbol_leads(leads, TODAY, evidence=evidence)

        row, = check([lead], [proof])
        self.assertEqual((row["identity"], row["symbol"]), ("identity_matched", "symbol_matched"))
        self.assertFalse(row["collectionAllowed"] or row["pricePublicationAllowed"])
        with self.assertRaises(ValueError):
            check([lead], [])
        a, b = check([lead, dict(lead, figi="BBG000BC1188", listingId="registry:XHEL:BBG000BC1188",
                                 isin="SE0005497732")], [proof, proof])
        self.assertEqual((a["identity"], b["identity"]), ("ambiguous_ticker", "ambiguous_ticker"))
        notice["published"] = "2026-01-01"
        row, = check([lead], [proof])
        self.assertEqual((row["identity"], row["symbol"]), ("historical_notice", "identity_required"))
        self.assertEqual(row["historicalCacheCheck"], "symbol_matched")
        self.cache["symbols"].clear()
        row, = check([lead], [proof])
        self.assertEqual(row["historicalCacheCheck"], "no_confirmed_symbol")

    def test_instrument_evidence_cannot_create_symbol_or_grant(self):
        import json
        from test_exchange_identity import instrument_fixture
        lead, inv, ref, proof = instrument_fixture("XHEL", None)
        cache = self.cache
        cache["symbols"] = {}
        def review(leads, evidence):
            with mock.patch.object(Path, "read_text", side_effect=[json.dumps(x) for x in (inv,ref,cache)]), \
                    mock.patch.object(Path, "write_text", self.fail), mock.patch("urllib.request.urlopen", self.fail):
                rows = N.review_symbol_leads(leads, TODAY, evidence=evidence)
            for row in rows:
                self.assertFalse(row["collectionAllowed"] or row["pricePublicationAllowed"])
                self.assertNotIn("code", row)
                self.assertNotIn("close", row)
            return rows
        row, = review([lead],[proof])
        self.assertEqual((row["identity"],row["symbol"]), ("identity_matched","no_confirmed_symbol"))
        cache["symbols"][lead["listingId"]] = dict(self.entry, isin=lead["isin"])
        self.assertEqual(review([lead],[proof])[0]["symbol"], "symbol_matched")
        cache["symbols"]["other"] = dict(self.entry)
        self.assertEqual(review([lead],[proof])[0]["symbol"], "ambiguous_symbol")
        self.assertEqual(review([lead, lead],[proof, proof])[0]["identity"], "ambiguous_ticker")
        import copy
        other = copy.deepcopy(proof)
        other["lookup"]["data"][0]["ticker"] = "DIFFERENT"
        second = dict(lead, figi="BBG000000001", listingId="registry:XHEL:BBG000000001", isin="SE0005497732")
        self.assertTrue(all(r["identity"] == "ambiguous_leads" for r in review([lead, second], [proof, other])))

    def test_private_diagnostic_has_no_network_or_grants(self):
        from unittest.mock import patch
        lumi = dict(listingId="registry:XOSL:BBG00Z5NB325", figi="BBG00Z5NB325",
                    mic="XOSL", isin="NO0010927288", currency="NOK")
        with patch("urllib.request.urlopen", side_effect=AssertionError), patch.object(Path, "write_text", self.fail):
            rows = N.review_symbol_leads([lumi, self.lead, self.lead], date(2099, 1, 1))
            wrong = N.review_symbol_leads([self.lead | dict(currency="SEK")], date(2099, 1, 1))
        self.assertEqual([r["identity"] for r in rows], ["unsupported_venue", "ambiguous_leads", "ambiguous_leads"])
        self.assertEqual(wrong[0]["identity"], "currency_conflict")
        for row in rows + wrong:
            self.assertEqual(row["symbol"], "identity_required")
            self.assertFalse(row["collectionAllowed"] or row["pricePublicationAllowed"])


class FullSymbolListTests(unittest.TestCase):
    def setUp(self):
        from test_exchange_identity import instrument_fixture
        self.lead, self.inventory, self.registry, self.proof = instrument_fixture()
        self.cache = dict(schemaVersion=1, source="EODHD exchange symbol lists, matched by ISIN",
                          exchanges={"ST": TODAY.isoformat()}, symbols={})
        self.row = dict(Code="TEST-A", Isin=self.lead["isin"], Currency="SEK", Exchange="ST",
                        Type="Common Stock", MIC="XSTO", ShareClass="A", Active=True)
        self.other = dict(self.row, Code="SOMETHING", Isin="SE0005497732", ShareClass=None)
        self.receipt = dict(url=N.API + "exchange-symbol-list/ST", checkedAt=TODAY.isoformat(),
                            complete=True, filtered=False, total=2, rows=[self.row, self.other])

    def check(self, expected, *, row=None, other=None, receipt=None):
        import json
        from copy import deepcopy
        supplied = self.receipt | {"rows": [self.row | (row or {}), self.other | (other or {})]}
        supplied.update(receipt or {})
        before = deepcopy(supplied)
        with mock.patch.object(Path, "read_text", side_effect=[
                json.dumps(x) for x in (self.inventory, self.registry, self.cache)]), \
                mock.patch.object(Path, "write_text", self.fail), mock.patch.object(N, "_get", self.fail):
            result, = N.review_symbol_leads([self.lead], TODAY, evidence=[self.proof], full_lists={"ST": supplied})
        self.assertEqual(result["symbol"], expected)
        self.assertEqual(set(result), {"listingId", "identity", "symbol", "collectionAllowed", "pricePublicationAllowed"})
        self.assertFalse(result["collectionAllowed"] or result["pricePublicationAllowed"])
        self.assertEqual(supplied, before)

    def test_verified_independently_of_target_cache(self):
        self.check("symbol_matched")
        self.check("no_confirmed_symbol", row={"Isin": "FI4000586409"})
        self.check("symbol_conflict", row={"Currency": "EUR"})

    def test_filtered_or_malformed_list_is_not_absence(self):
        for change in (dict(filtered=True), dict(complete=1), dict(total=True), dict(total=1),
                       dict(rows=[]), dict(rows=[self.row, None]), dict(cursor="next"),
                       dict(url=self.receipt["url"]+"?symbols=TEST-A"), dict(url=N.API+"exchange-symbol-list/HE"),
                       dict(rows=[self.row, {"Code": None}]), dict(rows=[self.row], total=2)):
            with self.subTest(change=change):
                self.check("incomplete_list", receipt=change)
        for stamp in (None, "2026-12-22", "2026-12-14"):
            self.check("list_review_due", receipt={"checkedAt": stamp})

    def test_full_list_cannot_repair_incomplete_or_expired_proof(self):
        self.proof["firds"]["checkedAt"] = "2026-12-01"
        self.check("identity_required")
        self.proof["firds"]["checkedAt"] = TODAY.isoformat()
        self.proof["lookup"]["data"][0]["ticker"] = "TESTB"
        self.check("identity_required")

    def test_reused_codes_and_ambiguous_isins_before_filtering(self):
        for other in (self.row, {"Code": "TEST-A"}, {"Code": "TEST-A", "Isin": None},
                      {"Code": "TEST-A", "Active": False}, {"Code": "test-a"},
                      {"Isin": self.lead["isin"]}, {"Isin": self.lead["isin"], "Currency": "EUR"}):
            with self.subTest(other=other):
                self.check("ambiguous_symbol", other=other)

    def test_missing_class_or_venue_requires_confirmation(self):
        for field in ("MIC", "ShareClass", "Active"):
            changed = self.row.copy()
            del changed[field]
            self.check("symbol_candidate_only", receipt={"rows": [changed, self.other]})

    def test_unknown_class_on_both_sides_is_not_confirmation(self):
        from test_exchange_identity import instrument_fixture
        self.lead, self.inventory, self.registry, self.proof = instrument_fixture("XSTO", None)
        self.check("symbol_candidate_only", row={"ShareClass": None})
        self.check("symbol_conflict", row={"ShareClass": "A"})

    def test_list_cannot_override_newer_or_stale_cache(self):
        self.check("list_review_due", receipt={"checkedAt": "2026-12-20"})
        self.cache["exchanges"]["ST"] = "2026-12-14"
        self.check("list_review_due")

    def test_identity_and_inactive_holds(self):
        for change in (dict(MIC="FNSE"), dict(ShareClass="B"), dict(Active=False), dict(Active=1),
                       dict(Suspended=True), dict(Status="withdrawn"), dict(FIGI="BBG000000001"),
                       dict(Exchange="HE"), dict(Type="ETF"), dict(Code="WRONG.ST"),
                       dict(Reassigned=True), dict(Delisted=True), dict(LEI="different"),
                       dict(suspended=True), dict(active=False), dict(shareClass="B")):
            with self.subTest(change=change):
                self.check("symbol_conflict", row=change)

    def test_stored_and_claimed_symbol_conflicts(self):
        self.lead["symbol"] = "OTHER.ST"
        self.check("symbol_conflict")
        del self.lead["symbol"]
        entry = dict(code="TEST-A.ST", isin=self.lead["isin"], mic="XSTO", currency="SEK",
                     matched=TODAY.isoformat())
        self.cache["symbols"]["other"] = entry
        self.check("ambiguous_symbol")
        self.cache["symbols"] = {self.lead["listingId"]: dict(entry, code="OTHER.ST")}
        self.check("symbol_conflict")
        self.cache["symbols"][self.lead["listingId"]] = entry
        self.check("symbol_matched")


if __name__ == "__main__":
    unittest.main()
