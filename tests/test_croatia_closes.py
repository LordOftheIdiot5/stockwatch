import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import croatia_closes as Z  # noqa: E402

TODAY = date(2026, 12, 20)


def row(day, o, h, lo, c, model="CT", cls="EQTY"):
    return {"date_yyyy_MM_dd": day, "trading_model_id": model, "security_class_id": cls, "open_price_n": o,
            "high_price_n": h, "low_price_n": lo, "last_price_n": c, "volume_n": 10.0}


DOC = {"ErrMsg": "", "rows": [row("2026-12-18", 1178, 1184, 1170, 1176),
                              row("2026-12-18", 0, 0, 0, 0, model="<span>block</span>"),
                              row("2026-12-17", 1170, 1180, 1165, 1174),
                              row("2026-12-16", 1, 1, 1, 0)]}


class Targets(unittest.TestCase):
    def test_isin_and_filters(self):
        inv = {"grid:XZAG:KOEI": {"mic": "XZAG", "isin": "HRKOEIRA0009"}, "grid:XZAG:KODT": {"mic": "XZAG"},
               "grid:XZAG:X": {"mic": "XZAG", "isin": "HRXXXXXX0001"}, "grid:XWAR:ELT": {"mic": "XWAR", "isin": "PLELEKT00016"}}
        t = Z.targets(inv, {"grid:XZAG:KODT": {"isin": "HRKODTRA0007"}}, priced={"grid:XZAG:X"})
        self.assertEqual([(x["listingId"], x["isin"]) for x in t],
                         [("grid:XZAG:KODT", "HRKODTRA0007"), ("grid:XZAG:KOEI", "HRKOEIRA0009")])


class Parse(unittest.TestCase):
    def test_continuous_trading_only(self):
        rows = Z.parse(DOC, TODAY)
        self.assertEqual([(r["date"], r["close"]) for r in rows], [("2026-12-18", 1176.0), ("2026-12-17", 1174.0)])

    def test_error_message_rejected(self):
        self.assertEqual(Z.parse(DOC | {"ErrMsg": "Unknown security"}, TODAY), [])


class Collect(unittest.TestCase):
    def test_row_and_failure(self):
        w = [{"listingId": "a", "mic": "XZAG", "isin": "HRKOEIRA0009"}, {"listingId": "b", "mic": "XZAG", "isin": "HRKODTRA0007"}]
        rows, failed = Z.collect(w, TODAY, lambda isin, d: DOC if isin == "HRKOEIRA0009" else {"rows": []}, pause=0)
        self.assertEqual(failed, ["b"])
        r = rows[0]
        self.assertEqual((r["close"], r["currency"], r["previous"]["close"], r["changePct"]), (1176.0, "EUR", 1174.0, 0.17))


class PreserveCloses(unittest.TestCase):
    def setUp(self):
        self.want = [{"listingId": "grid:XZAG:KOEI", "mic": "XZAG", "isin": "HRKOEIRA0009"}]
        self.lid = self.want[0]["listingId"]
        rows, failed = Z.collect(self.want, TODAY, lambda *args: DOC, pause=0)
        self.assertFalse(failed)
        self.saved = rows[0]

    def merge(self, rows, *, prior=None, failed=False, when=TODAY):
        self.reasons = {}
        return Z.merge(rows, {"rows": [self.saved] if prior is None else prior},
                       [self.lid] if failed else [], when, want=self.want, reasons=self.reasons)

    def test_older_batch_does_not_replace_fresher_close_or_refresh_its_date(self):
        old = self.saved | {"date": "2026-12-15"}
        self.assertEqual(self.merge([old]), [self.saved | {"priceStatus": "retained"}])
        self.assertEqual(self.reasons, {self.lid: "older_batch"})
        self.assertNotIn("priceStatus", self.saved)
        self.assertEqual(self.merge([old], prior=[])[0]["date"], old["date"])

    def test_ambiguous_target_cannot_retain_or_adopt_a_price(self):
        self.want.append(self.want[0] | {"listingId": "unrelated"})
        self.assertEqual(self.merge([self.saved]), [])

    def test_exact_or_newer_session_can_clear_retained(self):
        for day in ("2026-12-18", "2026-12-19"):
            current = self.saved | {"date": day}
            self.assertEqual(self.merge([current], prior=[self.saved | {"priceStatus": "retained"}]), [current])

    def test_absent_retains_only_exact_current_target(self):
        self.assertEqual(self.merge([], failed=True), [self.saved | {"priceStatus": "retained"}])
        for changes in ({"mic": "XOSL"}, {"isin": "HRKODTRA0007"}, {"currency": "USD"},
                        {"listingId": "other"}, {"sourceUrl": "https://example.org/"}):
            with self.subTest(changes=changes):
                self.assertEqual(self.merge([], prior=[self.saved | changes], failed=True), [])
                self.assertEqual(self.merge([self.saved | changes], prior=[]), [])
        self.assertEqual(Z.merge([], {"rows": [self.saved]}, [self.lid], TODAY, want=[]), [])

    def test_thirty_day_limit_on_both_dated_prices(self):
        kept, = self.merge([], failed=True, when=date(2027, 1, 17))
        self.assertEqual((kept["date"], kept["priceStatus"]), ("2026-12-18", "retained"))
        self.assertNotIn("previous", kept)
        self.assertNotIn("changePct", kept)
        self.assertEqual(self.merge([], failed=True, when=date(2027, 1, 18)), [])

    def test_reject_invalid_rows_in_both_directions(self):
        for changes in ({"date": "2026-12-21"}, {"date": "2026-02-31"}, {"date": "2026-11-10"},
                        {"date": "20261217"}, {"volume": -1}, {"high": float("inf")}, {"close": True},
                        {"close": float("nan")}, {"open": None}, {"low": 0}, {"high": 2}):
            bad = self.saved | changes
            with self.subTest(changes=changes):
                self.assertEqual(self.merge([bad], prior=[]), [])
                self.assertEqual(self.merge([], prior=[bad], failed=True), [])
                self.assertEqual(self.merge([bad]), [self.saved | {"priceStatus": "retained"}])
        self.assertEqual(self.merge([], prior=[self.saved, self.saved], failed=True), [])

    def test_invalid_or_foreign_response_cannot_replace_a_price(self):
        raw = DOC["rows"][0]
        for doc in (None, [], {"rows": 2}, DOC | {"isin": "HRKODTRA0007"},
                    {"rows": [raw | {"currency": "USD"}]}, {"rows": [raw | {"last_price_n": True}]},
                    {"rows": [raw | {"date_yyyy_MM_dd": "2026-12-21"}]},
                    {"rows": [raw | {"date_yyyy_MM_dd": "2026-12-01"}]},
                    {"rows": [raw, raw | {"last_price_n": 1175}]}):
            rows, failed = Z.collect(self.want, TODAY, lambda *args: doc, pause=0)
            self.assertEqual((rows, failed), ([], [self.lid]))

    def test_source_diagnostics_contain_no_response_details(self):
        for error, code in ((ValueError("sensitive"), "invalid_payload"),
                            (OSError("sensitive"), "transport_error"),
                            (Z.urllib.error.HTTPError("hidden", 429, "sensitive", {}, None), "http_error")):
            def fail(*args):
                raise error
            reasons = {}
            self.assertEqual(Z.collect(self.want, TODAY, fail, 0, reasons=reasons), ([], [self.lid]))
            self.assertEqual(reasons, {self.lid: code})


if __name__ == "__main__":
    unittest.main()
