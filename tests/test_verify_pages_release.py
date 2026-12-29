import hashlib,importlib.util,json,tempfile,unittest
from io import BytesIO
from unittest.mock import Mock,patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sp=importlib.util.spec_from_file_location("verify_pages_release",ROOT/"scripts/verify_pages_release.py")
m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m)
class Tests(unittest.TestCase):
    def release(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base=Path(temp.name)
        self.addCleanup(setattr,m,"ROOT",m.ROOT)
        m.ROOT=base/"checkout"
        env=patch.dict(m.os.environ,RUNNER_TEMP=str(base))
        env.start()
        self.addCleanup(env.stop)
        self.artifact=base/"stockwatch-public"
        (self.artifact/"data").mkdir(parents=True)
        for p in m.PATHS:
            (m.ROOT/p).parent.mkdir(parents=True,exist_ok=True)
            (m.ROOT/p).write_bytes(p.encode())
        identity={"schema":1,"generation":1,"payloadHash":"a"*64}
        for path,doc in ((m.DIRECTORY,identity),(m.CLOSES,{"session":"2026-12-28"})):
            raw=json.dumps(doc).encode()
            (m.ROOT/path).write_bytes(raw)
            (self.artifact/path).write_bytes(raw)
        dates=["2026-12-29","2026-12-30","2026-12-31","2027-01-01","2027-01-02","2027-01-03","2027-01-04"]
        self.feed=dict(identity,fromDate=dates[0],throughDate=dates[-1])
        self.daily=dict(self.feed,days=[{"date":d,"listed":{"status":"unavailable"},
                                        "unlisted":{"status":"available","items":[]}} for d in dates])
        self.write_pair()

    def write_pair(self):
        raw=(json.dumps(self.daily)+"\n").encode()
        (self.artifact/m.DAILY).write_bytes(raw)
        self.feed["issuerDailySha256"]=hashlib.sha256(raw).hexdigest()
        (self.artifact/m.FEED).write_text(json.dumps(self.feed),encoding="utf-8")

    def serve(self,path,n):
        root=self.artifact if path in m.GENERATED else m.ROOT
        return (root/path).read_bytes()

    def test_bounded_eventual_consistency(self):
        self.release()
        attempts=[]
        def fetch(p,n):
            attempts.append((p,n))
            return b"stale" if n==1 else self.serve(p,n)
        result=m.check(attempts=2,interval=0,fetch=fetch,probe=lambda p,n:404)
        self.assertTrue(all(x["match"] for x in result.values()))
        self.assertEqual(len(attempts),2*(len(m.PATHS)+len(m.GENERATED)))
        for p in ("data/company-directory-v1.json","data/company-intelligence-v1.json",
                  "data/company-issuer-daily-v1.json","data/cboe-eod-closes-v1.json"):
            self.assertIn(p,result)
        for p in m.GENERATED:
            self.assertFalse((m.ROOT/p).exists())

    def test_rejects_stale_content(self):
        self.release()
        for target in ("index.html",m.DIRECTORY,m.FEED,m.DAILY,m.CLOSES):
            def fetch(p,n):
                return self.serve(p,n)+(b" " if p==target else b"")
            with self.subTest(target=target),self.assertRaisesRegex(RuntimeError,"do not match"):
                m.check(attempts=1,interval=0,fetch=fetch,probe=lambda p,n:404)

    def test_missing_and_oversized_public_responses_fail(self):
        self.release()
        class Response(BytesIO):
            def geturl(self):
                return self.url

        def open_public(req,timeout):
            path=req.full_url.split("?")[0][len(m.BASE):]
            if path==m.DAILY and missing:
                raise FileNotFoundError(path)
            body=self.serve(path,1)
            if path==m.DAILY:
                body=body.ljust(m.LIMITS[path]+1,b" ")
            response=Response(body)
            response.url=req.full_url
            return response

        for missing in (True,False):
            with self.subTest(missing=missing),patch.object(m,"urlopen",open_public),self.assertRaises(RuntimeError):
                m.check(attempts=1,probe=lambda p,n:404)

    def test_rejects_conflicting_artifact_before_probing(self):
        self.release()
        fetch,probe=Mock(),Mock()
        def invalid():
            with self.assertRaises((ValueError,FileNotFoundError)):
                m.check(attempts=1,fetch=fetch,probe=probe)
            fetch.assert_not_called()
            probe.assert_not_called()

        for path in (m.FEED,m.DAILY,m.CLOSES,m.DIRECTORY):
            local=self.artifact/path
            original=local.read_bytes()
            local.unlink()
            with self.subTest(missing=path):
                invalid()
            local.write_bytes(original+b" ")
            with self.subTest(conflict=path):
                if path==m.FEED:
                    local.write_bytes(b'{"generation":1,'+original[1:])
                invalid()
            local.write_bytes(original)
        for doc,field,value in ((self.feed,"generation",True),(self.daily,"generation",2),
                                (self.feed,"payloadHash","b"*64),(self.daily,"payloadHash",None),
                                (self.feed,"throughDate","2027-01-05"),(self.daily,"fromDate","2026-12-28"),
                                (self.feed,"fromDate","2026-12-29T00:00:00Z"),
                                (self.daily["days"][0],"date","2026-12-29T01:00:00+01:00"),
                                (self.daily,"days",self.daily["days"][:-1]),
                                (self.daily["days"][1],"date","2026-12-29")):
            with self.subTest(field=field,value=value):
                original=doc[field]
                doc[field]=value
                self.write_pair()  # Recompute the digest so each semantic check stands alone.
                invalid()
                doc[field]=original

    def test_size_limits_include_trailing_bytes(self):
        self.release()
        for path,limit in ((m.FEED,1_499_000),(m.DAILY,950_000),(m.CLOSES,2*1024*1024)):
            with self.subTest(path=path):
                oversized=b"x"*(limit+1)
                self.assertEqual(len(m.read_bounded(BytesIO(oversized[:-1]),path)),limit)
                with self.assertRaisesRegex(ValueError,"Oversized"):
                    m.read_bounded(BytesIO(oversized),path)
                local=self.artifact/path
                original=local.read_bytes()
                local.write_bytes(oversized)
                with self.assertRaisesRegex(ValueError,"Oversized"):
                    m.expected_files(self.artifact)
                local.write_bytes(original)
    def test_v98_new_css_and_v97_source_health_assets_are_deploy_verified(self):
        for path in ("index.html","v4.js","overview-parity-v98.css","overview-target-v110.css","overview-firstfold-v116.css","news-compact-v116.css","workspace-density-v110b.css","workspace-density-v110b.js","overview-structure-v110d.css","overview-structure-v110d.js","overview-geo-v110e.css","overview-geo-v110e.js","brand/world-land-ne110.svg","directory.html","research.html","search.html","data-products.html","brand/data-portal.js","brand/data-portal.css","welcome.html","brand/workspace-navigation-v112.css","brand/workspace-navigation-v112.js",
                     "company-cockpit-v110c.css","company-cockpit-v110c.js","company-workflow-v113.js","core-research-v113.css","native-chart.js","terminal.js","secondary-markets-v114.js","secondary-markets-v114.css","calendar.html","shipping.html","spreads.html","commodities.html","shorts.html","compare.html","spreads.html",
                     "nasdaq-notices-v100.js","nasdaq-notices-v100.css","news.html",
                     "global-market-pulse.js","heatmap-experience-v93.js",
                     "overview-watchlist-v99.js","overview-watchlist-v99.css",
                     "health.html","price-evidence-v97.js","price-evidence-v97.css"):
            self.assertIn(path,m.PATHS)
        self.assertEqual(len(m.PATHS),len(set(m.PATHS)))
    def test_v119c_high_detail_shipping_assets_are_part_of_production_parity(self):
        for path in ("shipping.html","shipping-atlas-v118.js",
                     "shipping-mapfirst-v119.js","shipping-mapfirst-v119.css",
                     "shipping-map-polish-v119b.css",
                     "brand/world-land-ne50-v119c.svg",
                     "brand/world-borders-ne50-v119c.svg",
                     "data/shipping-world-borders-v119.json"):
            self.assertIn(path,m.PATHS)
            self.assertTrue((ROOT/path).is_file(),path)
        self.assertEqual(len(m.PATHS),len(set(m.PATHS)))
    def test_v121_pulse_code_and_1_50m_geography_are_deployment_verified(self):
        for path in ("shipping.html","shipping-market-pulse-v121.mjs",
                     "shipping-market-pulse-v121.css","scripts/maritime-pulse-v121.mjs",
                     "brand/world-land-ne50-v119c.svg",
                     "brand/world-borders-ne50-v119c.svg"):
            self.assertIn(path,m.PATHS)
            self.assertTrue((ROOT/path).is_file(),path)
    def test_requires_exact_production_origin(self):
        with self.assertRaises(ValueError):
            m.check(base="https://example.invalid/",attempts=1,interval=0,fetch=lambda p,n:b"fake")
    def test_excluded_paths_fail_closed_even_when_public_files_match(self):
        self.release()
        for code in (200,301,302,403,429,500,522,None):
            with self.subTest(code=code),self.assertRaises(RuntimeError):
                m.check(attempts=1,interval=0,fetch=self.serve,probe=lambda p,n:code)
        result=m.check(attempts=1,interval=0,fetch=self.serve,probe=lambda p,n:410)
        self.assertEqual({p for p,v in result.items() if v.get("excluded")},set(m.EXCLUDED_PATHS))
    def test_actual_http_probe_uses_get_without_reading_body(self):
        from urllib.error import HTTPError
        for code in (404,410,302,403):
            def opener(req,timeout):
                self.assertEqual(req.get_method(),"GET")
                self.assertEqual(req.full_url.split("?")[0],m.BASE+m.EXCLUDED_PATHS[0])
                raise HTTPError(req.full_url,code,"fixture",{},BytesIO(b"never log this"))
            self.assertEqual(m.exclusion_status(m.BASE,m.EXCLUDED_PATHS[0],1,opener=opener),code)
        self.assertIsNone(m.NoRedirect().redirect_request(None,None,302,None,None,"https://example.invalid"))
if __name__=="__main__":unittest.main()
