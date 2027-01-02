"""Synthetic only. No private investors, citations or research are needed."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from investor_research import review, review_disclosures


class InvestorResearchTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(id="INV001", name="Sølv group", country="NO")
        self.roster = dict(schemaVersion=1, investors=[self.row])
        self.intake = dict(self.row, vehicle_candidates=["Fjell Å AS"], status="unverified",
                           collection_enabled=False)
        self.registry = dict(version=1, investors=[self.intake])
        self.source = dict(id="INV001", candidate="Fjell Å AS", role="manager", date="2025-12-31",
                           title="Fjell – annual report", url="https://example.org/doc.pdf?VersionId=Ab-1_2#page=3",
                           hold=None, next="Check the mandate.")
        self.sidecar = dict(version=1, evidence=[self.source])

    def check(self):
        return review(registry=self.registry, roster=self.roster, sidecar=self.sidecar, as_of="2026-01-10")

    def test_independent_queues_and_no_public_output(self):
        before = copy.deepcopy((self.registry, self.roster, self.sidecar))
        result = self.check()
        self.assertEqual(result["counts"], dict(groups=1, withSources=1, citations=1, withoutVehicle=0, dated=1))
        case, = result["cases"]
        self.assertTrue(result["privateReviewOnly"])
        self.assertFalse(result["publicationEligible"] or case["collectionEnabled"] or case["publicationEligible"])
        self.assertEqual(case["holds"], ["unknown_rights"])
        self.assertEqual(case["rights"], "unknown")
        self.assertIn(self.source["next"], case["next"])
        case["evidence"][0]["title"] = "Different"
        case["candidates"].clear()
        self.assertEqual(before, (self.registry, self.roster, self.sidecar))

    def test_every_group_including_private_addition_and_missing_vehicle(self):
        for n in range(2, 32):
            row = dict(self.row, id="INV%03d" % n, name="Example %d" % n)
            self.registry["investors"].append(dict(self.intake, **row, vehicle_candidates=[]))
            if n <= 30:
                self.roster["investors"].append(row)
        result = self.check()
        self.assertEqual(result["counts"]["groups"], 31)
        self.assertEqual(result["counts"]["withoutVehicle"], 30)
        self.assertEqual(result["cases"][-1]["holds"], ["not_in_public_roster", "no_vehicle", "missing_source"])
        self.assertTrue(all(c["next"] and c["holds"] for c in result["cases"]))

    def test_role_never_becomes_personal_ownership(self):
        for role in ("family", "vehicle", "manager", "fund", "owner", "foundation", "historical"):
            self.source["role"] = role
            case, = self.check()["cases"]
            self.assertEqual(case["evidence"][0]["role"], role)
            self.assertNotIn("positions", case)
            self.assertFalse(case["publicationEligible"])

    def test_hold_without_date_or_group_link(self):
        self.source.update(date=None, candidate=None, role="unresolved", hold="No mandate.")
        case, = self.check()["cases"]
        self.assertEqual(case["holds"], ["undated", "unresolved_role", "source_hold", "unknown_rights"])
        self.assertIsNone(case["evidence"][0]["date"])

    def test_duplicate_id_document_and_identity_conflicts(self):
        for rows in (self.registry["investors"], self.roster["investors"]):
            rows.append(rows[0])
            with self.assertRaises(ValueError):
                self.check()
            rows.pop()
        self.sidecar["evidence"].append(dict(self.source, url=self.source["url"][:-1]+"8"))
        with self.assertRaises(ValueError):
            self.check()
        self.sidecar["evidence"].pop()
        for row, changes in ((self.row, dict(name="Another", country="DK", id="INV111")),
                             (self.intake, dict(vehicle_candidates=["AS", "as"], collection_enabled=True,
                                                status="active")),
                             (self.source, dict(id="INV999", date="2025-02-29", candidate="Other", role="investor",
                                                title=" ", next="", rights="licensed"))):
            for k, v in changes.items():
                before = row.copy()
                row[k] = v
                with self.subTest(key=k), self.assertRaises(ValueError):
                    self.check()
                row.clear()
                row.update(before)

    def test_dates_and_links(self):
        self.source["date"] = "2026-01-11"
        with self.assertRaises(ValueError):
            self.check()
        self.source["date"] = "2026-01-10"
        for url in ("http://example.org/x", "https://localhost/x", "https://x@example.org/",
                    "https://example.org/doc?api_key=value", "https://example.org/\\x",
                    "https://example.org/#page=unknown", "https://example.org/%0d"):
            self.source["url"] = url
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.check()


class DisclosureTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(transactionId="event-101", holderId="holder-7", issuerId="issuer-1",
                        securityId="issuer-1.class-A", securityTitle="Class A", role="direct_holder",
                        form="4", table="NONDERIV_TRANS", code="P", direction="A",
                        amendment=False, status="original", transactionDate="2026-03-02",
                        publishedAt="2026-03-03T23:58:59Z", reportedShares="12.5",
                        filingUrl="https://example.org/record-1#page=3", sourceRowKey="1")

    def proof(self, row):
        return dict(record=copy.deepcopy(row), reviewed=True, privateReviewAllowed=True,
                    validFrom="2026-03-01T00:00:00Z", validUntil="2026-04-01T00:00:00Z")

    def run_review(self, *rows, **settings):
        args = dict(records=list(rows), proofs=[self.proof(self.row)], seen=[],
                    since="2026-03-03T00:00:00Z", as_of="2026-03-04T00:00:00Z")
        return review_disclosures(**{**args, **settings})

    def test_two_explicit_sides_and_delay(self):
        sale = dict(self.row, transactionId="event-102", sourceRowKey="2", direction="D", code="S")
        before = copy.deepcopy(self.row)
        result = self.run_review(sale, self.row, proofs=[self.proof(self.row), self.proof(sale)])
        buy, sold = result["candidates"]
        self.assertEqual((buy["side"], sold["side"]), ("buy", "sale"))
        self.assertEqual((buy["reportedShares"], buy["disclosureLagDays"], buy["detectionDelaySeconds"]),
                         ("12.5", 1, 61))
        self.assertNotIn("firstPurchase", buy)
        self.assertTrue(result["privateReviewOnly"])
        self.assertFalse(result["publicationEligible"])
        self.assertEqual(result["suppressed"], {})
        self.assertEqual(before, self.row)

    def test_exact_independent_review_and_rights(self):
        for change in (dict(holderId="holder-2"), dict(issuerId="issuer-3"), dict(securityId="class-B"),
                       dict(securityTitle="Class B"), dict(sourceRowKey="2"), dict(reportedShares="13"),
                       dict(transactionId="event-2"), dict(filingUrl="https://example.org/other"),
                       dict(code="S", direction="D"), dict(transactionDate="2026-03-01")):
            with self.subTest(change=change):
                self.assertFalse(self.run_review(dict(self.row, **change))["candidates"])
        proof = self.proof(self.row)
        for bindings in ([], [proof, proof], [dict(proof, reviewed=1)], [dict(proof, privateReviewAllowed=False)],
                         [dict(proof, validUntil="2026-03-04T00:00:00Z")],
                         [dict(proof, validFrom="2026-03-04T00:00:00Z")],
                         [dict(proof, revoked=True)]):
            with self.subTest(bindings=bindings):
                self.assertFalse(self.run_review(self.row, proofs=bindings)["candidates"])

    def test_no_implied_transactions_or_ambiguous_actors_even_if_reviewed(self):
        for key, values in {
            "transactionId": ["", None, "unknown"],
            "holderId": ["na", "issuer-1", "INV001", "vehicle:inv007", "held:pending"],
            "issuerId": ["inv999", "pending:1", "id:0000", "id.N.A."],
            "securityId": ["class:unknown", "pending:1", "id:unverified", "other_NA"],
            "role": ["indirect", "manager", "joint", "reporting_person", None],
            "form": ["4/A", "13F", "13F-HR"], "status": ["correction", "withdrawn", "backfill"],
            "table": ["DERIV_TRANS", "position_delta"], "amendment": [True, 0],
            "code": ["G", "M", "S", None, []], "direction": ["D", "gift"],
            "reportedShares": ["0.00", "-7", "1e3", True, None],
            "sourceRowKey": [""], "securityTitle": [" ", "unknown", "?", "N/A", "Class pending"],
            "filingUrl": ["http://example.org/report"],
        }.items():
            for value in values:
                row = dict(self.row, **{key: value})
                proofs = [] if key == "transactionId" else [self.proof(row)]
                with self.subTest(field=key, value=value):
                    self.assertFalse(self.run_review(row, proofs=proofs)["candidates"])
        self.assertFalse(self.run_review(dict(issuerId="issuer-1", reportedShares="3"),
                                         dict(issuerId="issuer-1", reportedShares="4"))["candidates"])

    def test_freshness_and_strict_dates(self):
        for change in (dict(transactionDate="2026-02-24"), dict(transactionDate="2026-02-29"),
                       dict(transactionDate="2026-03-04"), dict(publishedAt="2026-03-04T00:00:01Z"),
                       dict(publishedAt="2026-03-03T00:00:00Z"), dict(publishedAt="2026-03-03"),
                       dict(publishedAt="2026-03-03T11:05:00")):
            row = dict(self.row, **change)
            with self.subTest(change=change):
                self.assertFalse(self.run_review(row, proofs=[self.proof(row)])["candidates"])
        prior = dict(self.row, publishedAt="2026-03-02T23:59:59Z")
        self.assertFalse(self.run_review(prior, since="2026-03-01T00:00:00Z",
                                         proofs=[self.proof(prior)])["candidates"])

    def test_duplicate_replay_and_correction_in_both_orders(self):
        result = self.run_review(self.row, self.row.copy())
        self.assertEqual(len(result["candidates"]), 1)
        self.assertEqual(result["suppressed"], {"duplicate": 1})
        for change in ({}, dict(sourceRowKey="9"),
                       dict(transactionId="alias", filingUrl="https://example.org/record-1#page=8")):
            row = dict(self.row, **change)
            repeated = self.run_review(row, proofs=[self.proof(row)], seen=result["seen"])
            self.assertFalse(repeated["candidates"])
            self.assertEqual(repeated["suppressed"], {"replay_or_correction": 1})
        for change in (dict(transactionId="alias"), dict(reportedShares="14"),
                       dict(form="4/A", amendment=True, filingUrl="https://example.org/amendment")):
            revised = dict(self.row, **change)
            for rows in ((revised, self.row), (self.row, revised)):
                self.assertEqual(self.run_review(*rows)["suppressed"], {"conflict": 2})

    def test_amendment_before_original_remains_suppressed(self):
        amendment = dict(self.row, form="4/A", amendment=True, filingUrl="https://example.org/update")
        history = self.run_review(amendment)
        self.assertFalse(history["candidates"])
        replay = self.run_review(self.row, amendment, seen=history["seen"])
        self.assertEqual(history["seen"], replay["seen"])
        self.assertFalse(self.run_review(self.row, seen=replay["seen"])["candidates"])

    def test_bad_history_or_unbound_evidence_stops_replay(self):
        for settings in (dict(seen=[{}]), dict(proofs=[{}]), dict(since="2026-03-04T00:00:00Z")):
            with self.assertRaises(ValueError):
                self.run_review(self.row, **settings)

    def test_correction_with_unusable_locator_stops_batch(self):
        for change in (dict(form="4/A", filingUrl="http://example.org/new"),
                       dict(status="withdrawn", sourceRowKey="unknown"),
                       dict(amendment=True, filingUrl=None)):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "Correction"):
                self.run_review(self.row, dict(self.row, **change))

    def test_unidentified_correction_cannot_leave_original_eligible(self):
        revised = dict(self.row, form="4/A")
        del revised["transactionId"]
        for correction in (revised, dict(self.row, status="withdrawn", transactionId="id:pending")):
            for rows in ((correction, self.row), (self.row, correction)):
                with self.assertRaisesRegex(ValueError, "Correction"):
                    self.run_review(*rows)


class PositionTimelineTests(unittest.TestCase):
    def setUp(self):
        self.a = dict(investorId="INV031", holderId="holder-1", role="reporting_entity",
                      issuerId="issuer-2", securityId="security-1", shareClass="A",
                      observationId="obs-1", revision=1, asOf="2026-01-01", published="2026-01-02",
                      citation="https://example.org/one", shares=100, votesPpm=25000, basis="ordinary",
                      status="reported", reviewed=True, expires="2028-01-01")
        self.b = dict(self.a, asOf="2026-02-01", published="2026-02-02", shares=80, votesPpm=26000,
                      observationId="obs-2", citation="https://example.org/two")

    def timeline(self, *rows):
        from investor_research import position_timeline
        return position_timeline(observations=rows, as_of="2027-01-01")["positions"]

    def test_ownership_and_vote_deltas_are_not_trades(self):
        result = self.timeline(self.a, self.b)
        self.assertEqual(result, self.timeline(self.b, self.b, self.a))
        self.assertEqual((result[1]["sharesDelta"], result[1]["votesPpmDelta"]), (-20, 1000))
        self.assertNotIn("side", result[1])

    def test_absent_and_zero(self):
        for shares, expected in [(0, -100), (None, None)]:
            self.assertEqual(self.timeline(self.a, dict(self.b, shares=shares))[1]["sharesDelta"], expected)

    def test_corporate_actions_and_identity(self):
        for edit in [dict(basis="option_exercise"), dict(basis="split"), dict(basis="unknown"),
                     dict(shareClass="B"), dict(role="direct_holder"), dict(investorId="INV001")]:
            self.assertTrue(all(r["sharesDelta"] is None for r in self.timeline(self.a, dict(self.b, **edit))))

    def test_lineage_and_withdrawal(self):
        correction = dict(self.b, revision=2, shares=70)
        last = self.timeline(correction, self.b, self.a)[1]
        self.assertEqual((last["sharesDelta"], len(last["lineage"])), (-30, 2))
        removed = self.timeline(self.b, self.a, dict(correction, status="withdrawn"))[1]
        self.assertIsNone(removed["shares"])

    def test_invalid_evidence_and_conflicts(self):
        for change in (dict(revision=3), dict(shares=False), dict(votesPpm=1000001), dict(shares=3),
                       dict(observationId="obs-3"), dict(reviewed=False), dict(expires="2027-01-01"),
                       dict(revision=2, shareClass="B"), dict(citation="file:///C:/data")):
            with self.assertRaises(ValueError):
                self.timeline(self.a, self.b, dict(self.b, **change))

    def test_same_invalid_identity_on_both_dates(self):
        for edit in [dict(holderId="INV031"), dict(issuerId="id:inv001"), dict(securityId="INV009"),
                     dict(holderId="ISSUER-2"), dict(investorId="INV000"), dict(citation="https://example.org/")]:
            with self.assertRaises(ValueError):
                self.timeline(dict(self.a, **edit), dict(self.b, **edit))



class JointAndPortfolioTests(unittest.TestCase):
    def setUp(self):
        self.trade = dict(accession="0000000011-26-000001", row=1, form="4",
                          issuer="Issuer1", security="Sec1", shareClass="A",
                          filers=["0000000011","0000000012"], date="2026-01-06",
                          filed="2026-01-07T01:00:00Z", quantity=40, instrument="common_stock",
                          amends=None, code="P", direction="A", ownership="I")
        self.first = dict(self.trade, form="13F-HR", date="2025-12-31", managers=["0000000042"],
                          scope="aggregate", units="SH", discretion="DFND", complete=True, confidential=False)
        for field in ("code", "direction", "ownership"):
            del self.first[field]
        self.second = dict(self.first, accession="0000000011-26-000002", quantity=25,
                           filed="2026-04-13T09:00:00Z", date="2026-03-31")

    def compare(self, *rows, **changes):
        from investor_research import private_filing_history
        reviewed = {(r["accession"],r["row"]): dict(record=copy.deepcopy(r), reviewed=True,
                    retention=True, privateReview=True, expires="2027-01-01T00:00:00Z") for r in rows}
        for proof in reviewed.values():
            proof.update(changes)
        result = private_filing_history(rows=rows,reviewed=reviewed,as_of="2026-12-31T22:00:00Z")
        self.assertEqual(result["alerts"], [])
        return result

    def test_same_day_rows_are_distinct_and_not_personal(self):
        second = dict(self.trade, row=2)
        third = dict(self.trade, row=3, code="S", direction="D")
        joint = self.compare(self.trade, second, third, self.trade)["joint"]
        self.assertEqual([r["row"] for r in joint],[1,2,3])
        self.assertEqual([r["code"] for r in joint],["P","P","S"])
        self.assertTrue(all(r["kind"]=="joint_report" and len(r["filers"])==2 for r in joint))
        self.assertFalse(any("investorId" in r for r in joint))

    def test_conflicts_amendments_overlap_and_unknown_roles(self):
        alt = "0000000012-26-000003"
        for bad in (dict(quantity=2), dict(form="4/A", accession=alt, amends=self.trade["accession"]),
                    dict(accession=alt,filers=["0000000012","0000000013"])):
            other = dict(self.trade, **bad)
            for rows in ((self.trade, other),(other,self.trade)):
                self.assertFalse(self.compare(*rows)["joint"])
        for bad in (dict(direction="D"), dict(ownership="X"), dict(instrument="option"),
                    dict(filers=["0000000011"]), dict(quantity=True), dict(quantity=0)):
            self.assertFalse(self.compare(dict(self.trade,**bad))["joint"])

    def test_proof_missing_expired_or_wrong(self):
        for overrides in (dict(retention=1), dict(privateReview=False), dict(record={}),
                          dict(expires="2026-12-31T22:00:00Z"), dict(revoked=True)):
            self.assertFalse(self.compare(self.trade,**overrides)["joint"])
        for bad in (dict(accession="1"),dict(row=0),dict(row=True),dict(form="4/A"),
                    dict(filers=["0000000011","0000000011"])):
            with self.assertRaises(ValueError):
                self.compare(dict(self.trade,**bad))

    def test_adjacent_manager_comparison_is_never_a_trade(self):
        later = dict(self.second, filers=list(reversed(self.first["filers"])))
        result = self.compare(later, self.first, later)
        self.assertFalse(result["joint"])
        change, = result["comparisons"]
        self.assertEqual(change["difference"], -15)
        self.assertEqual(change["kind"], "reported_share_change")
        self.assertEqual(change["earlier"]["accession"],self.first["accession"])
        self.assertEqual(change["later"]["row"],1)
        self.assertNotIn("side",change)

    def test_omission_confidentiality_and_thresholds_break_comparability(self):
        for bad in (dict(complete=False),dict(confidential=True),dict(instrument="put"),dict(units="PRN"),
                    dict(form="13D"),dict(form="13G"),dict(shareClass="B"),dict(scope="subset"),
                    dict(filers=["0000000011"]),dict(managers=[]),dict(discretion="OTR"),
                    dict(security="Sec2"),dict(date="2026-06-30",filed="2026-07-08T09:00:00Z")):
            self.assertFalse(self.compare(self.first,dict(self.second,**bad))["comparisons"],bad)
        self.assertFalse(self.compare(self.first)["comparisons"])

    def test_no_bridge_across_manager_change_or_overlapping_funds(self):
        changed = dict(self.second,managers=["0000000043"])
        third = dict(self.second,accession="0000000011-26-000004",date="2026-06-30",filed="2026-07-08T09:00:00Z")
        self.assertFalse(self.compare(self.first,changed,third)["comparisons"])
        overlap = dict(self.second,accession="0000000042-26-000005",filers=["0000000042"],managers=[])
        self.assertFalse(self.compare(self.first,self.second,overlap)["comparisons"])

    def test_identity_collisions_and_portfolio_labels(self):
        for invalid in (dict(issuer="INV023"), dict(security="INV023"), dict(issuer="Sec1"),
                        dict(shareClass="aggregate"), dict(shareClass="A:other"), dict(shareClass="unknown")):
            self.assertFalse(self.compare(dict(self.first,**invalid),dict(self.second,**invalid))["comparisons"])

    def test_exact_type_proof(self):
        row = dict(self.trade, quantity=1)
        for bad in (dict(quantity=True), dict(row=True), dict(quantity=1.0)):
            self.assertFalse(self.compare(row,record=dict(row,**bad))["joint"])

    def test_explicit_options_are_separate_but_omissions_apply_to_whole_filing(self):
        option = dict(self.second,row=2,issuer="Issuer2",security="Sec8",instrument="put")
        self.assertEqual(len(self.compare(self.first,self.second,option)["comparisons"]),1)
        option["confidential"] = True
        self.assertFalse(self.compare(self.first,self.second,option)["comparisons"])



class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.roster = dict(schemaVersion=1, investors=[
            dict(id=f"INV{n:03}", name=f"Example {n}", country="NO") for n in range(1,31)])
        self.route = dict(id="route1", group="INV001", role="company", reporter="0000000011",
                          issuer="Issuer1", security="Sec1", shareClass="A", source="SEC", reviewed=True,
                          validFrom="2026-01-01T00:00:00Z", expires="2027-01-01T00:00:00Z", state="enabled")
        self.receipt = dict(route="route1", status="checked", checkedAt="2026-12-31T21:00:00Z",
                            scope=copy.deepcopy(self.route))
        self.fixtures = JointAndPortfolioTests()
        self.fixtures.setUp()
        self.rows = [self.fixtures.trade]

    def summary(self, routes=None, receipts=None):
        from investor_research import monitoring_coverage
        report = monitoring_coverage(roster=self.roster, mandates=[self.route] if routes is None else routes,
            receipts=[self.receipt] if receipts is None else receipts, rows=self.rows,
            reviewed={(r["accession"], r["row"]):dict(reviewed=True,retention=True,privateReview=True,
                      record=copy.deepcopy(r),expires="2027-01-01T00:00:00Z") for r in self.rows}, as_of="2026-12-31T22:00:00Z")
        self.assertFalse(report["publicationEligible"])
        self.assertTrue(report["privateReviewOnly"])
        self.assertEqual(report["alerts"],[])
        return {r["group"]:r for r in report["groups"]}

    def test_coverage_expands_without_assuming_complete_monitoring(self):
        groups = self.summary()
        self.assertEqual(len(groups),30)
        self.assertEqual(groups["INV001"]["status"],"partial")
        self.assertEqual(groups["INV001"]["routes"][0]["reviewReferences"],[(self.fixtures.trade["accession"],1)])
        self.assertEqual(sum(g["current"] for g in groups.values()),1)
        self.roster["investors"].append(dict(id="INV031",name="Extra",country="DK"))
        self.assertEqual(self.summary()["INV031"]["nextActions"],["identify_source"])
        self.assertEqual(self.summary(receipts=[])["INV001"]["status"],"unverified")

    def test_role_and_security_scope_must_match(self):
        for change in (dict(role="holder"),dict(shareClass="B"),dict(security="Sec2"),dict(reporter="0000000012")):
            self.assertEqual(self.summary(routes=[dict(self.route,**change)])["INV001"]["status"],"held")
        self.route["role"]="holder"
        self.receipt["scope"]=dict(self.route)
        self.assertEqual(self.summary()["INV001"]["routes"][0]["reviewReferences"],[])
        self.route["role"]="manager"
        self.receipt["scope"]=dict(self.route)
        self.assertEqual(self.summary()["INV001"]["routes"][0]["reviewReferences"],[])
        self.rows=[self.fixtures.first,self.fixtures.second]
        row=self.summary()["INV001"]["routes"][0]
        self.assertEqual(row["evidenceKind"],"portfolio")
        self.assertEqual(row["reviewReferences"],[(self.fixtures.second["accession"],1)])

    def test_current_check_never_overrides_correction_or_renewal(self):
        for change in (dict(state="revoked"), dict(reviewed=1), dict(state="paused"),
                       dict(expires="2026-12-31T22:00:00Z")):
            row=self.summary(routes=[dict(self.route,**change)])["INV001"]
            self.assertEqual(row["current"],0)
            self.assertEqual(row["routes"][0]["reviewReferences"],[])
        earlier=dict(self.receipt, checkedAt="2026-12-31T11:00:00Z",status="correction")
        later=dict(self.receipt, checkedAt="2026-12-31T21:30:00Z",status="failed")
        self.assertEqual(self.summary(receipts=[self.receipt,earlier])["INV001"]["nextActions"],["review_correction"])
        self.assertEqual(self.summary(receipts=[later,self.receipt])["INV001"]["nextActions"],["review_failed"])
        self.assertEqual(self.summary(receipts=[dict(self.receipt,checkedAt="2026-12-30T22:00:00Z")])["INV001"]["current"],0)

    def test_group_token_or_class_aggregate_is_never_a_route(self):
        for bad in (dict(reporter="holder.INV010"),dict(shareClass="aggregate"),dict(source="alias:INV010"),
                    dict(security="aggregate"),dict(issuer="mixed"),dict(reporter="all"),
                    dict(shareClass="INV012"),dict(shareClass="A:B")):
            with self.assertRaises(ValueError):
                self.summary(routes=[dict(self.route,**bad)])

    def test_conflicts_and_cross_group_attribution(self):
        with self.assertRaises(ValueError):
            self.summary(routes=[self.route,dict(self.route,group="INV002",id="route2")])
        with self.assertRaises(ValueError):
            self.summary(receipts=[self.receipt,dict(self.receipt,status="failed")])
        with self.assertRaises(ValueError):
            self.summary(routes=[dict(self.route,group="INV031")])

    def test_held_filing_requires_review_even_on_a_current_route(self):
        self.rows.append(dict(self.rows[0], form="4/A", accession="0000000011-26-000099",
                              amends=self.rows[0]["accession"]))
        row = self.summary()["INV001"]
        self.assertEqual(row["current"], 1)
        self.assertEqual(row["nextActions"], ["review_held_filing"])
        self.assertFalse(row["routes"][0]["reviewReferences"])
