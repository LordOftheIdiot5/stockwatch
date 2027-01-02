"""V101d issuer source-link triage: never confuse candidates with report files."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from issuer_ir_curation_v101 import curate, classify_link


class V101DCurationTests(unittest.TestCase):
    def setUp(self):
        self.registry=json.loads((ROOT/"scripts/issuer_ir_sources_v101.json").read_text())
        self.salm=next(x for x in self.registry["sources"] if x["ticker"]=="SALM.OL")

    def candidate(self,url,**kw):
        return {
            "ticker":"SALM.OL",
            "sourcePage":self.salm["landingPage"],
            "documentUrl":url,
            "linkText":"Annual Report 2025 Download",
            "kindCandidate":"annual_report","fiscalYearCandidate":2025,
            "quarterCandidate":None,
            "documentDownloaded":False,"privateRetentionApproved":False,
            **kw
        }

    def test_actual_report_files_and_landing_are_differentiated(self):
        rows=[
          self.candidate("https://www.salmar.no/files/2025-salmar-report.pdf"),
          self.candidate("https://www.salmar.no/files/2025-esef.zip",kindCandidate="esef"),
          self.candidate("https://ml-eu.globenewswire.com/Resource/Download/abc"),
          self.candidate("https://www.salmar.no/en/investor/financial-calendar/2025/",linkText="Calendar"),
          self.candidate("https://www.salmar.no/files/2025-salmar-report.pdf")
        ]
        r=curate({"schemaVersion":1,"generated":"2026-11-21T00:00:00Z","items":rows},self.registry)
        self.assertEqual(r["inputCandidateCount"],4)
        self.assertEqual(r["reviewQueueCount"],3)
        self.assertEqual(r["discardedCount"],1)
        self.assertEqual(r["byLinkType"],{"direct_file":2,"opaque_download":1,"other_page":1})
        self.assertTrue(all(not x["verifiedDocument"] and not x["documentStored"] for x in r["items"]))
        self.assertTrue(all(not x["privateRetentionApproved"] for x in r["items"]))

    def test_denies_cross_site_injected_and_fabricated_rights(self):
        bad=self.candidate("https://evil.example/annual-report-2025.pdf")
        with self.assertRaises(ValueError):
            curate({"schemaVersion":1,"items":[bad]},self.registry)
        bad=self.candidate("https://www.salmar.no/report-2025.pdf",privateRetentionApproved=True)
        with self.assertRaises(ValueError):
            curate({"schemaVersion":1,"items":[bad]},self.registry)
        bad=self.candidate("https://www.salmar.no/report-2025.pdf",documentDownloaded=True)
        with self.assertRaises(ValueError):
            curate({"schemaVersion":1,"items":[bad]},self.registry)
        bad=self.candidate("https://www.salmar.no/report-2025.pdf",sourcePage="https://evil.example/")
        with self.assertRaises(ValueError):
            curate({"schemaVersion":1,"items":[bad]},self.registry)

    def test_nonfiles_remain_outside_verified_review_queue(self):
        r=curate({"schemaVersion":1,"items":[self.candidate("https://www.salmar.no/en/news/some-results-2025")]},self.registry)
        self.assertEqual(r["reviewQueueCount"],0)
        self.assertEqual(r["discardedCount"],1)
        self.assertFalse(r["items"])
        self.assertIn("not verified reports",r["notice"])

    def test_classify_download_endpoints_without_claiming_format(self):
        typ,fmt=classify_link("https://ml-eu.globenewswire.com/Resource/Download/abc")
        self.assertEqual((typ,fmt),("opaque_download","unknown_type_requires_header_check"))
        self.assertEqual(classify_link("https://www.auss.no/investor/results-webcast/2025/annual-report-2025/")[0],"report_landing_page")
        self.assertEqual(classify_link("https://www.auss.no/content/file.PDF"),("direct_file","pdf"))


class PrivateDiscovery(unittest.TestCase):
    def setUp(self):
        self.roster = [dict(id="INV%03d" % i) for i in range(1,31)]
        window = dict(validFrom="2026-12-01T00:00:00Z", validUntil="2027-02-01T00:00:00Z")
        self.grant = dict(window, reviewed=True, privateReview=True, retention=True)
        ids = dict(reporterId="REP1", role="company", issuer="ISS1", securityId="SHARE.B", source="SRC1")
        self.route = dict(ids, **window, groupId="INV030", identityReviewed=True,
                          securityReviewed=True, monitored=True)
        self.row = dict(ids, status="original", publishedAt="2027-01-01T12:00:00Z",
                        headline="Primary insider notification", language="en", reference="REF12")

    def check(self, rows, routes=None, grant=None, seen=()):
        from issuer_ir_curation_v101 import private_investor_queue
        grants = {("ISS1", src): self.grant if grant is None else grant for src in ("SRC1","WIRE")}
        q = private_investor_queue(roster=self.roster, routes=[self.route] if routes is None else routes,
                    rows=rows, grants=grants, since="2026-12-20T00:00:00Z", as_of="2027-01-01T13:00:00Z", seen=seen)
        self.assertEqual(set(q["groups"]), {g["id"] for g in self.roster})
        self.assertFalse(q["alerts"] or q["publicationAllowed"] or q["collectionAllowed"])
        return q

    def test_shared_sources_replay_and_expansion(self):
        copy = dict(self.row, source="WIRE", language="da", headline="Ledende medarbejder")
        q = self.check([self.row,copy,self.row],[self.route,dict(self.route,source="WIRE")])
        first, = q["groups"]["INV030"]
        self.assertEqual(first["copies"],[("SRC1","en"),("WIRE","da")])
        self.assertNotIn("headline",first)
        self.assertFalse(self.check([self.row],seen=json.loads(json.dumps(q["seen"])))["groups"]["INV030"])
        self.roster.append(dict(id="INV031"))
        self.assertEqual(len(self.check([self.row],[dict(self.route,groupId="INV031")])["groups"]["INV031"]),1)

    def test_strict_rights_and_scope(self):
        for field in ("reviewed","privateReview","retention"):
            self.assertFalse(self.check([self.row],grant=dict(self.grant,**{field:1}))["groups"]["INV030"])
        for edit in (dict(identityReviewed=False), dict(securityReviewed=False), dict(monitored=False),
                     dict(paused=True),dict(validUntil="2027-01-01T13:00:00Z"),dict(validFrom="2027-01-01T12:01:00Z")):
            self.assertFalse(self.check([self.row],[dict(self.route,**edit)])["groups"]["INV030"])
        for edit in (dict(source="SRC2"),dict(issuer="ISS2"),dict(reporterId="REP2"),dict(securityId="SHARE.A"),
                     dict(role="person"),dict(publishedAt="2026-12-27T00:00:00Z")):
            self.assertFalse(self.check([dict(self.row,**edit)])["groups"]["INV030"])

    def test_conflicting_claims_and_supersession(self):
        self.assertFalse(self.check([self.row,dict(self.row,securityId="SHARE.A")])["groups"]["INV030"])
        self.assertFalse(any(self.check([self.row],[self.route,dict(self.route,groupId="INV001")])["groups"].values()))
        fix = dict(self.row,status="correction",reference="REF13",supersedes="REF12")
        for rows in ([fix,self.row],[self.row,fix]):
            q = self.check(rows)
            self.assertFalse(q["groups"]["INV030"])
            self.assertIn(("ISS1","REF12"),q["invalidate"])
        with self.assertRaises(ValueError):
            self.check([self.row],[dict(self.route,groupId="INV031")])


    def test_prior_reference_invalidated_on_conflicting_replay(self):
        seen = self.check([self.row])["seen"]
        for bad in (dict(self.row, reporterId="REP2"),dict(self.row,securityId="SHARE.A")):
            for rows in ([bad,self.row],[self.row,bad],[bad]):
                self.assertIn(("ISS1","REF12"), self.check(rows,seen=seen)["invalidate"])
        self.assertFalse(self.check([self.row],seen=seen)["invalidate"])

    def test_group_label_never_identifies_reporter_or_security(self):
        for edit in (dict(reporterId="group:INV030"),dict(securityId="id.INV020")):
            self.assertFalse(any(self.check([dict(self.row,**edit)],[dict(self.route,**edit)])["groups"].values()))


class NordicNotices(unittest.TestCase):
    def setUp(self):
        from hashlib import sha256
        base = PrivateDiscovery()
        base.setUp()
        self.row = dict(url="https://mfn.se/a/example/primary-insider", ticker="ISS.OL",
                        published=base.row["publishedAt"], headline=base.row["headline"],
                        match="source_issuer_name", sourceDomain="mfn.se", type="disclosure",
                        identityTier="issuer_verified", sourceFeed="mfn", lang=None)
        self.receipt = dict(base.row, url=self.row["url"], slug="example", ticker="ISS.OL",
                            source="mfn", reviewed=True, headlineSha256=sha256(self.row["headline"].encode()).hexdigest())
        self.args = dict(roster=base.roster, routes=[dict(base.route, source="mfn")],
                         grants={("ISS1", "mfn"): base.grant}, since="2026-12-30T00:00:00Z",
                         as_of="2027-01-01T13:00:00Z", notices=[self.row], receipts=[self.receipt])

    def run_queue(self, **kw):
        from issuer_ir_curation_v101 import private_nordic_queue
        result = private_nordic_queue(**{**self.args, **kw})
        self.assertFalse(result["alerts"] or result["collectionAllowed"] or result["publicationAllowed"])
        return result

    def test_review_only_and_dedupe(self):
        q = self.run_queue(notices=[self.row]*2)
        self.assertEqual(len(q["groups"]["INV030"]), 1)
        self.assertFalse(any(self.run_queue(seen=q["seen"])["groups"].values()))
        self.assertNotIn(self.row["headline"], str(q))

    def test_wrong_source_or_binding(self):
        for delta in [dict(ticker="WRONG"), dict(sourceFeed="newsweb"), dict(sourceDomain="mfn.se.example"),
                      dict(headline="Other insider"), dict(published="2027-01-01T11:00:00Z"),
                      dict(identityTier=None), dict(lang="da")]:
            self.assertFalse(any(self.run_queue(notices=[dict(self.row, **delta)])["groups"].values()))
        for delta in [dict(reporterId="REP2"),dict(securityId="B"),dict(slug="other"),
                      dict(reviewed=False),dict(role="person")]:
            self.assertFalse(any(self.run_queue(receipts=[dict(self.receipt, **delta)])["groups"].values()))
        self.assertEqual(self.run_queue(receipts=[])["holds"]["missing_receipt"],1)
        for patch in [dict(grants={}),dict(as_of="2027-01-02T12:00:00Z")]:
            self.assertFalse(any(self.run_queue(**patch)["groups"].values()))

    def test_correction_precedes_duplicate_suppression(self):
        key = ("ISS1","REF12")
        url = self.row["url"]+"-update"
        update = dict(self.receipt,url=url,reference="NEW",status="correction",supersedes=key[1])
        q = self.run_queue(notices=[self.row,dict(self.row,url=url)],receipts=[self.receipt,update],seen=[key])
        self.assertIn(key,q["invalidate"])
        self.assertNotIn(key,q["seen"])
        self.assertFalse(any(q["groups"].values()))
        with self.assertRaises(ValueError):
            self.run_queue(receipts=[self.receipt,dict(self.receipt,role="person")])


if __name__=="__main__":
    unittest.main()
