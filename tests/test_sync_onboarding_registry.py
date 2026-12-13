import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sync_onboarding_registry as s  # noqa: E402


def doc(*added, generation=1):
    return {"payload": {"schema": "stockwatch-company-registry/v1", "generation": generation, "added": list(added),
                        "baseline": {"count": 521}}, "signature": None}


L = lambda mic, sym, isin, name, status="enabled": {"id": f"listing:{mic}:{sym.replace(' ', '-')}", "kind": "listed", "name": name,
                                                    "mic": mic, "symbol": sym, "isin": isin, "country": "SE", "sector": "Construction", "status": status}
U = lambda reg, name, status="enabled": {"id": f"entity:SE:{reg}", "kind": "unlisted", "name": name, "mic": None, "symbol": None,
                                         "isin": None, "country": "SE", "sector": "Tech & space", "status": status}
WATCH = {"_comment": "kept", "tickers": [{"ticker": "NCC-B.ST", "name": "NCC", "sector": "Construction", "exchange": "Stockholm"},
                                         {"ticker": "NHY.OL", "name": "Norsk Hydro", "sector": "Mining & minerals", "exchange": "Oslo", "mic": "XOSL", "isin": "NO0005052605"}]}
UNL = {"schema": 1, "companies": [{"id": "neura", "aliases": ["NEURA Robotics"]}, {"id": "sit", "aliases": ["Swedish Implant Technology"]}], "items": []}


class SyncTests(unittest.TestCase):
    def run_sync(self, d, w=WATCH, u=UNL):
        w0, u0 = copy.deepcopy(w), copy.deepcopy(u)
        out = s.sync(d, w, u)
        self.assertEqual((w, u), (w0, u0), "inputs must not be mutated")
        return out

    def test_adds_listed_with_venue_ticker_and_keeps_curated_rows(self):
        w, u, r = self.run_sync(doc(L("XSTO", "LMGAB", "SE0030361606", "Linjemontage i Grästorp AB")))
        row = w["tickers"][-1]
        self.assertEqual(row["ticker"], "LMGAB.ST")
        self.assertEqual((row["exchange"], row["mic"], row["isin"], row["onboarding"]), ("Stockholm", "XSTO", "SE0030361606", "listing:XSTO:LMGAB"))
        self.assertEqual(row["name"], "Linjemontage i Grästorp")
        self.assertEqual(w["tickers"][:2], WATCH["tickers"])
        self.assertEqual(w["_comment"], "kept")
        self.assertEqual(r["added"], ["LMGAB.ST"])

    def test_share_class_and_unpriced_venue(self):
        w, _, _ = self.run_sync(doc(L("FNSE", "ESGR B", "SE0014428447", "ES Energy Save Holding AB"), L("NOTC", "APRILA", "NO0010816473", "Aprila Bank ASA")))
        self.assertEqual([t["ticker"] for t in w["tickers"][2:]], ["ESGR-B.ST", "APRILA.NOTC"])
        self.assertNotIn("priceSource", w["tickers"][2])
        self.assertIn("priceSource", w["tickers"][3])

    def test_us_listing_has_no_suffix(self):
        w, _, _ = self.run_sync(doc(L("XNAS", "NVDA", "US67066G1040", "NVIDIA Corporation")))
        self.assertEqual(w["tickers"][-1]["ticker"], "NVDA")
        self.assertNotIn("priceSource", w["tickers"][-1])

    def test_existing_listing_is_linked_not_duplicated(self):
        for c in (L("XOSL", "NHY", "NO0005052605", "Norsk Hydro ASA"), L("XSTO", "NCC B", "SE0000117970", "NCC AB")):
            w, _, r = self.run_sync(doc(c))
            self.assertEqual(len(w["tickers"]), 2)
            self.assertEqual(len(r["linked"]), 1)

    def test_unlisted_links_curated_alias_or_adds(self):
        _, u, r = self.run_sync(doc(U("5594914367", "SIT Swedish Implant Technology AB"), U("HRB768826", "NEURA Robotics GmbH"), U("1", "Consto AS")))
        self.assertEqual([x["registry"] for x in r["linked"]], ["entity:SE:5594914367", "entity:SE:HRB768826"])
        self.assertEqual(u["companies"][-1]["id"], "consto")
        self.assertEqual(u["companies"][-1]["aliases"], ["Consto", "Consto AS"])
        self.assertEqual(u["items"], [])

    def test_one_word_card_with_foreign_company_form_links_and_drops_earlier_copy(self):
        unl = {**UNL, "companies": UNL["companies"] + [{"id": "wandercraft", "aliases": ["Wandercraft"]},
                                                      {"id": "wandercraft-sas", "aliases": ["Wandercraft SAS"], "onboarding": "entity:SE:788627198"}]}
        _, u, r = self.run_sync(doc(U("788627198", "Wandercraft SAS"), U("917082308", "Bane NOR SF")), u=unl)
        self.assertEqual(r["linked"], [{"registry": "entity:SE:788627198", "existing": "wandercraft"}])
        self.assertIn("wandercraft-sas", r["removed"])
        self.assertEqual([x["id"] for x in u["companies"]], ["neura", "sit", "wandercraft", "bane-nor-sf"])
        self.assertEqual(u["companies"][-1]["name"], "Bane NOR")
        self.assertEqual(s.sync(doc(U("788627198", "Wandercraft SAS"), U("917082308", "Bane NOR SF")), WATCH, u)[1], u)

    def test_dotted_company_form_links_card_by_id_and_drops_earlier_copy(self):
        # Monumental B.V. (13 Dec 2026): the curated card's aliases are all longer phrases, and an
        # earlier sync had added its own copy because "B.V." was not stripped.
        unl = {**UNL, "companies": UNL["companies"] + [
            {"id": "monumental", "aliases": ["Monumental Robotics", "Monumental bricklaying"]},
            {"id": "monumental-b-v", "aliases": ["Monumental B.V."], "onboarding": "entity:SE:83427007"}]}
        _, u, r = self.run_sync(doc(U("83427007", "Monumental B.V.")), u=unl)
        self.assertEqual(r["linked"], [{"registry": "entity:SE:83427007", "existing": "monumental"}])
        self.assertEqual([x["id"] for x in u["companies"]], ["neura", "sit", "monumental"])
        self.assertEqual(s.card_key("Ferrovial S.p.A."), "FERROVIAL")
        self.assertEqual(s.name_key("Monumental B.V."), "MONUMENTAL B V", "worker nameKey parity must not change")

    def test_card_id_match_is_exact_only(self):
        _, u, r = self.run_sync(doc(U("2", "SIT Holding Partners AB")))
        self.assertEqual(r["linked"], [])
        self.assertEqual(u["companies"][-1]["id"], "sit-holding-partners")

    def test_paused_or_gone_removes_only_own_rows_and_is_idempotent(self):
        d1 = doc(L("XSTO", "LMGAB", "SE0030361606", "Linjemontage AB"), U("1", "Consto AS"))
        w, u, _ = self.run_sync(d1)
        again = self.run_sync(d1, w, u)
        self.assertEqual((again[0], again[1]), (w, u))
        d2 = doc(L("XSTO", "LMGAB", "SE0030361606", "Linjemontage AB", status="paused"), generation=2)
        w2, u2, r = self.run_sync(d2, w, u)
        self.assertEqual(w2["tickers"], WATCH["tickers"])
        self.assertEqual(u2["companies"], UNL["companies"])
        self.assertEqual(sorted(r["removed"]), ["LMGAB.ST", "consto"])

    def test_rejects_unexpected_registry(self):
        import json, tempfile, os
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump({"payload": {"schema": "other"}}, f)
        try:
            with self.assertRaises(ValueError):
                s.fetch_registry(f.name)
        finally:
            os.unlink(f.name)


if __name__ == "__main__":
    unittest.main()
