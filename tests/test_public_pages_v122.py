import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from build_public_pages_v122 import build, MANIFEST, reviewed
from verify_pages_release import PATHS,EXCLUDED_PATHS

# Live inputs rotate in ordinary Pages jobs. Only an explicit editorial review
# should require the three exact historical snapshots.
snapshot_test = unittest.skipUnless(os.environ.get("STOCKWATCH_TEST_COMPANY_REVIEW") == "1",
                                    "offline company snapshot review only")


class CompanyReviewTest(unittest.TestCase):
    inputs = ["data/company-directory-v1.json", "data/company-relationships.json",
              "data/unlisted-news-reviewed-n41.json", "company-preview.html", "sitemap.xml", "robots.txt"]
    routes = [["company-equinor.html", "ref:XOSL:EQNR"], ["company-1x.html", "unlisted:1x"]]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(self.manifest["offline_company_review"], self.routes)
        self.assertTrue(set(self.inputs) <= set(self.manifest["files"]))
        self.manifest.update(files=self.inputs.copy(), patterns=[], derived=[])

    def test_record_selection_rejects_conflicts(self):
        row = {"id": "sample", "kind": "listed"}
        wrong = dict(row, kind="unlisted")
        self.assertEqual(reviewed([row], **row), row)
        for rows in ([], [wrong], [row, row], [row, wrong]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                reviewed(rows, **row)

    @snapshot_test
    def test_explicit_opt_in_only(self):
        normal, review = self.base / "ordinary", self.base / "review"
        build(ROOT, normal, self.manifest)
        build(ROOT, review, self.manifest, review_companies=True)
        def files(folder):
            return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
        self.assertEqual(files(normal), set(self.inputs) | {".nojekyll"})
        self.assertEqual(files(review), files(normal) | {r[0] for r in self.routes})
        for name in files(normal):
            self.assertEqual((review / name).read_bytes(), (normal / name).read_bytes())
        for path, issuer in self.routes:
            html = (review / path).read_text(encoding="utf-8")
            self.assertEqual(html.count('rel="canonical"'), 1)
            self.assertIn(f'rel="canonical" href="https://stocks.nordl.dev/{path}"', html)
            self.assertIn('name="robots" content="noindex, nofollow"', html)
            self.assertIn('company-preview.html?id=' + issuer.replace(":", "%3A"), html)
            self.assertNotIn("<script", html)
            self.assertNotIn(path, (review / "sitemap.xml").read_text(encoding="utf-8"))
        eq, robot = [(review / path).read_text(encoding="utf-8") for path, _ in self.routes]
        for fact in ("NO0010096985", "2024-12-23", "10% of Ørsted", "historical disclosure",
                     "https://www.equinor.com/news/20241223-completes-10-percent-stake-orsted"):
            self.assertIn(fact, eq)
        for fact in ("Unlisted", "2024-08-30", "NEO Beta", "prototype", "current availability",
                     "https://www.1x.tech/discover/announcement-1x-unveils-neo-beta-a-humanoid-robot-for-the-home"):
            self.assertIn(fact, robot)

    def test_wrong_routes_and_collisions_are_rejected(self):
        eq, robot = self.routes
        for routes in ([eq], [eq, eq], [eq, robot, ["other.html", "third"]],
                       [[eq[0], robot[1]], robot], [["../outside", eq[1]], robot]):
            with self.subTest(routes=routes), self.assertRaisesRegex(ValueError, "review routes"):
                build(ROOT, self.base / "bad", dict(self.manifest, offline_company_review=routes),
                      review_companies=True)
        with self.assertRaisesRegex(ValueError, "public file list"):
            build(ROOT, self.base / "bad", dict(self.manifest, files=self.inputs + [eq[0]]))

    @snapshot_test
    def test_conflicting_or_missing_inputs(self):
        def mutate(doc, case):
            if case == "duplicate":
                rows = doc["companies"]
                rows.append(next(r for r in rows if r["id"] == "unlisted:1x"))
            elif case == "identity":
                next(r for r in doc["companies"] if r["id"] == "ref:XOSL:EQNR")["isin"] = "other"
            elif case == "reversed":
                stake = next(r for r in doc["relationships"] if r["id"] == "equinor-to-orsted-2024-12-23")
                stake["from"], stake["to"] = stake["to"], stake["from"]
            else:
                next(r for r in doc["companies"] if r["id"] == "1x").pop("activityEvidence")

        repo = self.base / "repo"
        (repo / "data").mkdir(parents=True)
        for rel in self.inputs:
            (repo / rel).write_bytes((ROOT / rel).read_bytes())
        for case, index in (("duplicate", 0), ("identity", 0), ("reversed", 1), ("missing", 2)):
            with self.subTest(case=case):
                src = repo / self.inputs[index]
                original = src.read_bytes()
                doc = json.loads(original)
                mutate(doc, case)
                src.write_text(json.dumps(doc), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Unreviewed company input"):
                    build(repo, self.base / case, self.manifest, review_companies=True)
                for path, _ in self.routes:
                    self.assertFalse((self.base / case / path).exists())
                src.write_bytes(original)


class PublicPagesTest(unittest.TestCase):
    def test_actual_manifest_and_release_parity(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"public"
            build(ROOT,out,json.loads(MANIFEST.read_text()))
            for route, _ in CompanyReviewTest.routes:
                self.assertFalse((out / route).exists())
            import hashlib
            feed=out/"data/company-intelligence-v1.json"
            self.assertLessEqual(feed.stat().st_size,1_499_000)
            doc=json.loads(feed.read_bytes())
            raw = (out / "data/company-issuer-daily-v1.json").read_bytes()
            self.assertLessEqual(len(raw), 950_000)
            self.assertEqual(doc["issuerDailySha256"], hashlib.sha256(raw).hexdigest())
            daily = json.loads(raw)
            self.assertEqual(len(daily["days"]), 7)
            for field in ("generation", "payloadHash", "fromDate", "throughDate"):
                self.assertEqual(doc[field], daily[field])
            history=json.loads((out/"data/company-history-v1.json").read_bytes())
            directory=json.loads((out/"data/company-directory-v1.json").read_bytes())
            self.assertLessEqual((out/"data/company-history-v1.json").stat().st_size,1_499_000)
            # Optional evidence may be omitted as one block to keep the reader limit.
            if "sync" not in history:
                if "coverage" in history:
                    from datetime import datetime, timezone
                    from company_history import sync_evidence
                    registry=json.loads((out/"data/onboarding-registry.json").read_bytes())
                    rows=sync_evidence(out/"data",directory,registry,history,datetime.now(timezone.utc))
                    self.assertIsNotNone(rows)
                    self.assertGreater(len(json.dumps(dict(history,sync=rows),separators=(",",":")))+1,1_499_000)
            else:
                self.assertEqual(set(history["sync"]),{c["id"] for c in directory["companies"]})
                for company in directory["companies"]:
                    row=history["sync"][company["id"]]
                    if company["kind"]=="listed":
                        self.assertNotIn("unlisted",row)
                        self.assertLessEqual(set(row.get("primary",{})) | set(row.get("rotating",{})),
                                             set(company["listingIds"]))
                    else:
                        self.assertFalse({"primary","rotating"} & row.keys())
            self.assertEqual(doc["schema"],1)
            for field in ("generation","payloadHash"):
                self.assertEqual(doc[field],history[field])
            self.assertEqual(doc["truncated"],len(doc["items"])<doc["eligible"])
            self.assertEqual(len(doc["items"]),len({r["id"] for r in doc["items"]}))
            sources={}
            for name,meta in doc["inputs"].items():
                if meta["status"]=="available":
                    payload=(out/"data"/name).read_bytes()
                    self.assertEqual(hashlib.sha256(payload).hexdigest(),meta["sha256"])
                    sources[name]=json.loads(payload)["items"]
            for row in doc["items"]:
                self.assertIn(row["companyId"],history["periods"])
                self.assertEqual(set(row),{"id","companyId","kind","published","topic","file","row"})
                self.assertIn(row["kind"],("named_mention","issuer_disclosure"))
                source=sources[row["file"]][row["row"]]
                self.assertNotEqual(source.get("identityTier"),"review_candidate")
            for p in PATHS:
                self.assertEqual((out/p).read_bytes(),(ROOT/p).read_bytes(),p)
            for p in ("docs","tests","database","deploy","worker",".github","scripts/nordl-private-storage-v122.mjs","data/seen.json"):
                self.assertFalse((out/p).exists(),p)
            for p in EXCLUDED_PATHS:
                self.assertFalse((out/p).exists(),p)
            self.assertEqual([p.name for p in (out/"scripts").iterdir()],["maritime-pulse-v121.mjs"])
    def test_daily_cannot_be_copied_or_generated_unbound(self):
        daily = "data/company-issuer-daily-v1.json"
        with tempfile.TemporaryDirectory() as d:
            for files, derived in [([daily], []), ([], [daily]), ([], [daily, "data/company-intelligence-v1.json"])]:
                with self.assertRaisesRegex(ValueError, "requires a generated intelligence feed"):
                    build(ROOT, Path(d) / "public", dict(files=files, patterns=[], derived=derived))

    def test_unknown_derived_file_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,"Unexpected generated artifact"):
                build(ROOT,Path(d)/"public",dict(files=[],patterns=[],derived=["data/internal.json"]))

    def test_every_pages_upload_uses_isolated_artifact(self):
        # Scan-generated data commits have a separate deploy job. Never let
        # another workflow bypass the publication manifest.
        uploads=[]
        for path in sorted((ROOT/".github/workflows").glob("*.y*ml")):
            workflow=path.read_text(encoding="utf-8")
            for chunk in workflow.split("uses: actions/upload-pages-artifact@")[1:]:
                with self.subTest(workflow=path.name):
                    step=chunk.split("\n      - ",1)[0]
                    self.assertIn("path: ${{ runner.temp }}/stockwatch-public",step)
                    self.assertIn('python scripts/build_public_pages_v122.py --out "$RUNNER_TEMP/stockwatch-public"',workflow)
                    self.assertIn("python tests/test_public_pages_v122.py",workflow)
                    self.assertIn("python scripts/verify_pages_release.py",workflow)
                uploads.append(path.name)
        self.assertEqual(sorted(uploads),["open-data.yml","pages.yml","scan.yml"])
    def test_private_m00_documentation_does_not_trigger_pages(self):
        import fnmatch
        workflow=(ROOT/".github/workflows/pages.yml").read_text(encoding="utf-8")
        push=workflow.split("  push:\n",1)[1].split("  workflow_dispatch:",1)[0]
        self.assertIn("    branches: [main]",push)
        filters=[line.strip()[3:-1] for line in push.split("    paths-ignore:\n",1)[1].splitlines() if line.strip().startswith("- '")]
        self.assertEqual(filters,["docs/NORDL-EXECUTION-LOG.md","docs/NORDL-M00-*.md"])
        def ignored(p):return any(fnmatch.fnmatchcase(p,f) for f in filters)
        self.assertTrue(ignored("docs/NORDL-EXECUTION-LOG.md"))
        self.assertTrue(ignored("docs/NORDL-M00-DATA-BASELINE.md"))
        for p in json.loads(MANIFEST.read_text())["files"]+["data/news-store/2026-12.json","data/sec-companyfacts/0001045810.json","scripts/build_public_pages_v122.py","scripts/public-pages-manifest-v122.json",".github/workflows/pages.yml"]:
            self.assertFalse(ignored(p),p)
        self.assertIn("  workflow_dispatch:",workflow)
    def test_unknown_paths_not_published_and_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);root=base/"repo";root.mkdir()
            (root/"index.html").write_text("public")
            (root/"private.json").write_text("private")
            m={"files":["index.html"],"patterns":[]}
            build(root,base/"public",m)
            self.assertFalse((base/"public/private.json").exists())
            (root/"link.html").symlink_to(root/"private.json")
            with self.assertRaises(ValueError):
                build(root,base/"bad",{"files":["link.html"],"patterns":[]})
            with self.assertRaises(ValueError):
                build(root,base/"bad2",{"files":["../outside"],"patterns":[]})
            with self.assertRaises(ValueError):
                build(root,root/"out",m)


class InvestorDirectoryTest(unittest.TestCase):
    files = ["investors.html", "sw2/investor-model.mjs", "sw2/investors-v1.mjs",
             "sw2/investors-v1.css", "data/investors-public-v1.json"]

    original_pin = "51f55d5947ff44d199f7aa53697b121108fe767eadee3f3be97b61fc98cd8cd9"

    @staticmethod
    def roster_pin(rows):
        import hashlib
        triples = [[r["id"], r["name"], r["country"]] for r in rows]
        raw = json.dumps(triples, ensure_ascii=False, separators=(",", ":")).encode()
        return hashlib.sha256(raw).hexdigest()

    def assert_projection(self, data, approved):
        import unicodedata
        self.assertEqual(set(data), {"schemaVersion", "generatedAt", "observations", "investors"})
        self.assertIs(type(data["schemaVersion"]), int)
        self.assertEqual(data["schemaVersion"], 1)
        self.assertIsNone(data["generatedAt"])
        self.assertEqual(data["observations"], [])
        rows = data["investors"]
        self.assertIsInstance(rows, list)
        self.assertTrue(30 <= len(rows) <= 999)
        names = set()
        for i, row in enumerate(rows, 1):
            self.assertEqual(set(row), {"id", "name", "country"})
            self.assertEqual(row["id"], f"INV{i:03d}")
            self.assertIn(row["country"], ("NO", "SE", "DK", "US", "CA"))
            name = row["name"]
            self.assertIsInstance(name, str)
            self.assertTrue(name == name.strip() and name.isprintable() and len(name) <= 120)
            folded = unicodedata.normalize("NFKD", name.casefold()).replace("ø", "o").replace("æ", "ae")
            key = "".join(c for c in folded if c.isalnum())
            self.assertTrue(key and key not in names)
            names.add(key)
        # No newly approved suffix can change the original identities or order.
        self.assertEqual(self.roster_pin(rows[:30]), self.original_pin)
        self.assertEqual(self.roster_pin(rows), approved)

    def test_directory_projection_only(self):
        import re
        files = json.loads(MANIFEST.read_text(encoding="utf-8"))["files"]
        self.assertEqual(sorted(p for p in files if "investor" in p.lower()), sorted(self.files))
        data = json.loads((ROOT/self.files[-1]).read_text(encoding="utf-8"))
        # The isolated gate below executes the actual validator. Independently
        # compare the same full pin from its reviewed source, never the payload.
        model = (ROOT/"sw2/investor-model.mjs").read_text(encoding="utf-8")
        pins = re.findall(r'^const projection = (original|"[0-9a-f]{64}");$', model, re.M)
        self.assertEqual(len(pins), 1)
        approved = self.original_pin if pins[0] == "original" else json.loads(pins[0])
        self.assert_projection(data, approved)

    def test_append_requires_separate_review(self):
        data = json.loads((ROOT/self.files[-1]).read_text(encoding="utf-8"))
        original = data["investors"][:30]
        self.assert_projection(dict(data, investors=original), self.original_pin)
        row = {"id": "INV031", "name": "Fixture Group", "country": "SE"}
        extra = dict(row, id="INV032", name="Example Two")
        expanded = [*original, row]
        pin = "e3307f044a7b377857c64a24228f6fb4f984210531236a21c1c2daf4e17defc1"
        self.assert_projection(dict(data, investors=expanded), pin)
        next_rows = [*expanded, extra]
        with self.assertRaises(AssertionError):
            self.assert_projection(dict(data, investors=expanded), self.original_pin)
        with self.assertRaises(AssertionError):
            self.assert_projection(dict(data, investors=next_rows), pin)
        self.assert_projection(dict(data, investors=next_rows), self.roster_pin(next_rows))
        for change in [dict(investors=[dict(original[0], name="Changed"), *expanded[1:]]),
                       dict(investors=[*original, dict(row, id="INV030")]),
                       dict(investors=[*original, dict(row, name="NORGES-BANK")]),
                       dict(investors=[*original, dict(row, vehicle_candidates=[])]),
                       dict(observations=[{"investorId":"INV031"}]), dict(projectionDigest=pin)]:
            altered = dict(data, investors=expanded) | change
            with self.subTest(fields=list(change)), self.assertRaises(AssertionError):
                self.assert_projection(altered, self.roster_pin(altered["investors"]))

    def test_isolated_directory_gate(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            public = Path(tmp)/"public"
            build(ROOT,public,{"files":self.files,"patterns":[]})
            def gate():
                return subprocess.run(["node", str(ROOT/"scripts/check_investor_publication.mjs"), str(public)],
                                      capture_output=True, text=True)
            first = gate()
            self.assertEqual(first.returncode, 0, first.stderr)
            count = len(json.loads((ROOT/self.files[-1]).read_text(encoding="utf-8"))["investors"])
            self.assertIn(f"{count} groups, 0 published observations", first.stdout)
            for forbidden in ["data/investor-registry.json","investor-report.csv","worker/investors/test.js","scripts/investor_intake.mjs"]:
                with self.subTest(extra=forbidden):
                    path = public/forbidden
                    path.parent.mkdir(parents=True,exist_ok=True)
                    path.write_text("synthetic",encoding="utf-8")
                    self.assertNotEqual(gate().returncode, 0)
                    path.unlink()
            # Check altered output independently of the prohibited directory.
            (public/"worker/investors").rmdir()
            self.assertEqual(gate().returncode, 0)
            path = public/self.files[-1]
            data = json.loads(path.read_text(encoding="utf-8"))
            data["observations"] = [{"investorId":"INV001"}]
            path.write_text(json.dumps(data),encoding="utf-8")
            self.assertNotEqual(gate().returncode, 0)

    def test_offline_crosswalk_only(self):
        import subprocess
        test = r"""
          import {matchInvestorKeys} from "./sw2/investor-model.mjs";
          import assert from "node:assert/strict";
          const keys = {investorId:"INV001",holderId:"holder-1",companyId:"issuer-1",
              listingId:"stock-A",shareClass:"A",mapId:"ref:XOSL:DEMO",role:"direct_registered"};
          const binding = {...keys,validFrom:"2026-01-01",validUntil:"2026-12-31"};
          const row = {...keys,asOf:"2026-05-12"};
          const match = (r,b) => matchInvestorKeys(r,b,"2026-06-01");
          assert.equal(match(row,[binding]),true);
          for(const key of Object.keys(keys)) assert.equal(match({...row,[key]:key==="role"?"beneficial_owner":"other"},[binding]),false);
          assert.equal(match(row,[]),false);
          assert.equal(match(row,[binding,{...binding,shareClass:"B"}]),false);
          assert.equal(match(row,[{...binding,validUntil:"2026-05-24"}]),false);
          assert.equal(match({...row,asOf:"2026-06-02"},[binding]),false);
          assert.equal(match(row,[{...binding,restricted:true}]),false);
        """
        subprocess.run(["node","--input-type=module","-e",test],check=True,cwd=ROOT)


    def test_private_evidence_review(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            public = Path(tmp)/"public"
            inputs = ["data/company-relationships.json","data/company-directory-v1.json"]
            build(ROOT,public,{"files":self.files+inputs,"patterns":[]})
            gate = ["node",str(ROOT/"scripts/check_investor_publication.mjs"),str(public)]
            normal = subprocess.check_output(gate,text=True)
            self.assertNotIn("documentReview",normal)
            review = subprocess.check_output(gate+["--evidence-review"],text=True)
            self.assertTrue(review.startswith(normal))
            report = json.loads(review.splitlines()[-1])
            roster = json.loads((public/"data/investors-public-v1.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(roster["investors"]), 30)
            self.assertEqual(report["groups"], len(roster["investors"]))
            self.assertFalse(report["publicationAllowed"])
            self.assertEqual(report["publishedPositions"],0)
            graph = json.loads((public/inputs[0]).read_text(encoding="utf-8"))
            equity = {r["id"] for r in graph["relationships"] if r["type"]=="equity_investment"}
            self.assertEqual(report["equityLinks"],len(equity))
            self.assertEqual(sum(report["routes"].values()),len(equity))
            rows = report["documentReview"] + report["blocked"]
            self.assertEqual({r["id"] for r in rows},equity)
            self.assertEqual(len(rows),len(equity))
            self.assertNotIn("investorId",review)
            self.assertNotIn("https://",review)
            self.assertTrue(report["documentReview"])
            modes = {r["id"]:r["reasons"] for r in report["blocked"]}
            self.assertIn("ambiguous-class",modes["lundbergs-to-husqvarna-2026-11-24"])
            self.assertIn("lundbergs-to-alleima-2026-11-24",{r["id"] for r in report["documentReview"]})
            self.assertEqual(subprocess.check_output(gate,text=True),normal)
            (public/inputs[0]).write_text("{}",encoding="utf-8")
            self.assertNotEqual(subprocess.run(gate+["--evidence-review"],capture_output=True).returncode,0)

    def test_synthetic_manager_vehicle_security_review(self):
        import subprocess
        test = r"""
          import {reviewInvestorIdentity} from "./sw2/investor-model.mjs";
          import assert from "node:assert/strict";
          const confirmed = {validFrom:"2026-01-01",validUntil:"2026-12-31",verified:true,verifiedOn:"2026-04-04"};
          const group = {investorId:"INV001",groupName:"Example Group"};
          const manager = {investorId:"INV001",managerId:"manager-1",legalName:"Example Manager Ltd"};
          const vehicle = {managerId:"manager-1",vehicleId:"fund-1",holderId:"holder-1",role:"direct_registered"};
          const security = {companyId:"issuer-1",listingId:"stock-A",shareClass:"A",
                            isin:"ZZ0000000001",mic:"XAAA",mapId:"ref:XAAA:DEMO"};
          const row = {...group,...manager,...vehicle,...security,asOf:"2026-03-31",filedOn:"2026-04-02",
                       accession:"fixture:report-1",amendment:"original"};
          const evidence = {
            filings:[{...row,...confirmed,source:"fixture:filing-proof"}],
            groups:[{...group,...confirmed,source:"fixture:group"}],
            managers:[{...manager,...confirmed,source:"fixture:manager"}],
            vehicles:[{...vehicle,...confirmed,source:"fixture:vehicle"}],
            securities:[{...security,...confirmed,source:"fixture:security"}]
          };
          const inspect = (r={},e={}) => reviewInvestorIdentity({...row,...r},{...evidence,...e},"2026-04-30");
          assert.deepEqual(inspect(),{status:"matched",reason:"synthetic-identities-only",publicationAllowed:false});
          function hold(r,e,why) {
            const result = inspect(r,e);
            assert.equal(result.status,"held");
            assert.equal(result.publicationAllowed,false);
            if (why) assert.equal(result.reason,why);
          }
          for (const key of Object.keys({...group,...manager,...vehicle,...security})) hold({[key]:"other"});
          hold({role:"beneficial_owner"});
          hold({amendment:"restatement"},{},"amendment");
          hold({filedOn:"2026-03-02"},{},"filing");
          hold({filedOn:"2026-05-01"},{},"filing");
          hold({asOf:"2026-02-29"},{},"filing");
          hold({accession:""},{},"filing");
          hold({accession:"fixture:report-2"},{},"filings-missing");
          hold({},{filings:[{...evidence.filings[0],amendment:"corrected"}]},"amendment");
          hold({},{filings:[{...evidence.filings[0],verifiedOn:"2026-03-01"}]},"filings-unverified");
          for (const [kind,[proof]] of Object.entries(evidence)) {
            const check = (changed,why) => hold({}, {[kind]:changed},kind+"-"+why);
            check([],"missing");
            check([proof,proof],"overlap");
            check([{...proof,withdrawn:true}],"withdrawn");
            check([{...proof,verified:false}],"unverified");
            check([{...proof,source:""}],"unverified");
            check([{...proof,verifiedOn:"2026-05-01"}],"unverified");
            check([{...proof,validUntil:"2026-04-12"}],"stale");
            check([{...proof,validFrom:"2026-04-01"}],"stale");
            check([{...proof,revoked:true}],"unverified");
          }
          const [listing] = evidence.securities;
          hold({},{securities:[listing,{...listing,shareClass:"B"}]},"securities-ambiguous");
          hold({},{securities:[listing,{...listing,listingId:"other",mapId:"other"}]},"securities-ambiguous");
          hold({},{groups:[{...evidence.groups[0],groupName:"Trading alias"}]},"groups-mismatch");
          hold({},{securities:[{...listing,companyId:"wrong-issuer"}]},"securities-mismatch");
          hold({},{managers:[{...evidence.managers[0],legalName:"Similar alias"}]},"managers-mismatch");
          hold({},{vehicles:[{...evidence.vehicles[0],managerId:"different"}]},"vehicles-mismatch");
          hold({},{securities:[{...listing,isin:"ZZ0000000002"}]},"securities-mismatch");
          const {reviewPosition} = await import("./scripts/check_investor_publication.mjs");
          const position = {holderId:row.holderId,holderName:"Example vehicle",role:row.role,
            amendment:"original",verified:true,verifiedOn:"2026-04-05",shares:20,
            source:evidence.filings[0].source,accession:row.accession,rowId:"line-7",policy:"demo"};
          const source = {policy:position.policy,source:position.source,accession:position.accession,
            validFrom:"2026-04-06",validUntil:"2026-04-30",redistribution:true,withdrawn:false};
          const rights = {source,row:{...source,...row,rowId:"line-7",shares:20,holderName:position.holderName}};
          const check = (p=position,g=rights,r=row,e=evidence)=>reviewPosition(r,e,p,g,"2026-04-30");
          assert.deepEqual(check(),{status:"review-only",reason:"synthetic-checks-only",publicationAllowed:false});
          assert.equal(check(position,null).status,"held");
          assert.equal(check(position,{...rights,revoked:true}).status,"held");
          // Check temporal precedence independently. INVEST3 rejects a future
          // binding verified before its start date, so it must also stay held.
          const future = {...evidence.filings[0],validFrom:"2026-05-01",source:"fixture:next"};
          const futureFirst = {...evidence,filings:[future,...evidence.filings]};
          assert.equal(check(position,rights,row,futureFirst).status,"held");
          const old = {...evidence.filings[0],validUntil:"2026-03-30",verifiedOn:"2026-03-01",source:"fixture:old"};
          const oldFirst = {...evidence,filings:[old,...evidence.filings]};
          assert.equal(check(position,rights,row,oldFirst).status,"review-only");
          for(const kind of ["row","source"]){
            for(const change of [{redistribution:false},{withdrawn:true},{revoked:true},{validFrom:"2026-05-01"},
                {validUntil:"2026-04-29"},{source:"other"},{policy:"other"},{accession:"other"}]){
              assert.equal(check(position,{...rights,[kind]:{...rights[kind],...change}}).status,"held");
            }
          }
          for(const change of [{holderName:"Other"},{holderId:"other"},{role:"nominee"},{shares:21},
                {rowId:"line-8"},{amendment:"corrected"},{verified:false},{verifiedOn:"2026-05-02"}]){
            assert.equal(check({...position,...change}).status,"held");
          }
          assert.equal(check(position,rights,{...row,amendment:"restated"}).status,"held");
          assert.equal(check(position,rights,row,{...evidence,groups:[]}).status,"held");
          assert.equal(check(position,{source,row:{...rights.row,shareClass:"B"}}).status,"held");
          assert.equal(check(position,rights,row,{...evidence,securities:[listing,{...listing,shareClass:"B"}]}).status,"held");
        """
        with tempfile.TemporaryDirectory() as tmp:
            public = Path(tmp)/"public"
            build(ROOT,public,{"files":self.files,"patterns":[]})
            subprocess.run(["node","--input-type=module","-e",test,"investor-review",str(public)],
                           check=True,cwd=ROOT)


if __name__=="__main__":
    unittest.main()
