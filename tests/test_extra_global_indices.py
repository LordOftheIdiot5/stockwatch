import sys,tempfile,unittest,json
from datetime import datetime,date,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from extra_global_indices import parse,build,SOURCES
T=[{"Date":"20261118","Close":"307.55","Change":"0.94"},{"Date":"20261119","Close":"285.33","Change":"-22.22"}]
F=[{"Date":"1151118","FormosaIndex":"44216.00"},{"Date":"1151119","FormosaIndex":"42194.32"}]
class ExtraIndexTests(unittest.TestCase):
    def test_tpex(self):
        x=parse(SOURCES["tpex"],T,date(2026,11,20))
        self.assertAlmostEqual(x[-1]["changePct"],-7.224842,places=4)
    def test_formosa(self):
        x=parse(SOURCES["formosa"],F,date(2026,11,20))
        self.assertIsNone(x[0]["changePct"]);self.assertAlmostEqual(x[1]["changePct"],-4.57228,places=4)
    def test_gap_no_daily_return(self):
        x=parse(SOURCES["formosa"],[F[0],dict(F[1],Date="1151125")],date(2026,11,25))
        self.assertIsNone(x[-1]["changePct"])
    def test_provider_failure_retains_and_does_not_block_other(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);now=datetime(2026,11,20,7,tzinfo=timezone.utc)
            def get(s):return T if s["key"]=="tpex:TPEx" else F
            a=build(root,now,get)
            def fail(s):
                if s["key"]=="tpex:TPEx":raise TimeoutError()
                return F
            with self.assertRaises(RuntimeError):build(root,datetime(2026,11,21,7,tzinfo=timezone.utc),fail)
            b=json.loads((root/"data/global-index-tpex.json").read_text())
            self.assertEqual(b["latest"],a["tpex"]["latest"]);self.assertEqual(b["status"],"retained_after_error")

class TPExRolloverTests(unittest.TestCase):
    before = datetime(2026, 12, 31, 7, tzinfo=timezone.utc)
    holiday = datetime(2027, 1, 1, 7, tzinfo=timezone.utc)
    session = [dict(T[0], Date="20261230"), dict(T[1], Date="20261231")]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/"data/global-index-tpex.json"
        self.original = self.run_at(self.before, self.session)["tpex"]

    def run_at(self, when, payload, probe=False, other=F):
        def get(spec):
            if spec is SOURCES["formosa"]:
                return other
            if isinstance(payload, Exception):
                raise payload
            return payload
        return build(self.root, when, get, probe=probe)

    def assert_retained(self, out):
        for key in ("history","latest","lastSuccessAt"):
            self.assertEqual(out[key], self.original[key])
        self.assertEqual(out["status"], "market_closed")
        self.assertNotIn("errorType", out)

    def test_empty_after_prior_failure_and_weekend(self):
        with self.assertRaises(RuntimeError):
            self.run_at(self.holiday, TimeoutError())
        self.assert_retained(self.run_at(self.holiday, [])["tpex"])
        for day in [2,3]:
            out = self.run_at(self.holiday.replace(day=day), [])
            self.assert_retained(out["tpex"])
            self.assertEqual(out["formosa"]["status"], "ok")
        self.assert_retained(json.loads(self.path.read_text()))

    def test_local_midnight_and_market_open_probes_never_write(self):
        before = self.path.read_bytes()
        for instant in [datetime(2026,12,31,16,tzinfo=timezone.utc), datetime(2027,1,4,0,59,tzinfo=timezone.utc)]:
            self.assert_retained(self.run_at(instant, [], probe=True)["tpex"])
        for instant in [datetime(2026,12,31,15,59,tzinfo=timezone.utc), datetime(2027,1,4,1,tzinfo=timezone.utc),
                        datetime(2028,1,1,7,tzinfo=timezone.utc)]:
            with self.assertRaises(RuntimeError):
                self.run_at(instant, [], probe=True)
        self.assertEqual(self.path.read_bytes(), before)

    def test_reopen_at_normal_collection(self):
        self.run_at(self.holiday, [])
        reopen = datetime(2027,1,4,6,tzinfo=timezone.utc)
        with self.assertRaises(RuntimeError):
            self.run_at(reopen, [])
        failed = json.loads(self.path.read_text())
        self.assertEqual(failed["status"], "retained_after_error")
        self.assertEqual(failed["lastSuccessAt"], self.original["lastSuccessAt"])
        self.assertEqual(failed["history"], self.original["history"])
        result = self.run_at(reopen, [dict(T[0],Date="20270104")])["tpex"]
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["lastSuccessAt"], reopen.isoformat())
        self.assertEqual(result["latest"]["date"], "2027-01-04")

    def test_bad_history_or_identity_does_not_qualify(self):
        self.path.unlink()
        with self.assertRaises(RuntimeError):
            self.run_at(self.holiday, [])
        self.assertEqual(json.loads(self.path.read_text())["status"], "unavailable")
        first,last = self.original["history"]
        for edit in [dict(key=SOURCES["formosa"]["key"]),dict(endpoint="wrong"),dict(sourceUrl="wrong"),
                     dict(lastSuccessAt="2026-12-30T06:00:00+00:00"),dict(lastSuccessAt="invalid"),
                     dict(history=[]),dict(latest=first),dict(history=[first],latest=first),
                     dict(history=[first,last,last]),dict(history=[dict(first,changePct=0),last])]:
            with self.subTest(edit=list(edit)):
                self.path.write_text(json.dumps({**self.original, **edit}))
                with self.assertRaises(RuntimeError):
                    self.run_at(self.holiday, [])
                self.assertEqual(json.loads(self.path.read_text())["status"],
                                 "retained_after_error" if edit.get("history") != [] else "unavailable")

    def test_unchanged_response_only_and_formosa_independent(self):
        self.assert_retained(self.run_at(self.holiday, self.session)["tpex"])
        with self.assertRaisesRegex(RuntimeError,"failures: formosa"):
            self.run_at(self.holiday, [], other=[])
        self.assert_retained(json.loads(self.path.read_text()))
        for bad in (None, {}, [{}], [self.session[0]], [dict(T[0],Date="20270101")],
                    [dict(self.session[1],key="twse:FORMOSA")], [dict(self.session[1],Close="1")], [*self.session,dict(self.session[1],Close="2")]):
            with self.subTest(kind=type(bad).__name__):
                with self.assertRaisesRegex(RuntimeError,"failures: tpex"):
                    self.run_at(self.holiday, bad)
                retained = json.loads(self.path.read_text())
                self.assertEqual(retained["status"], "retained_after_error")
                self.assertEqual(retained["history"], self.original["history"])
