import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class CompanyEconomicSegments(unittest.TestCase):
    def setUp(self):
        self.seg = json.loads((ROOT / "data/company-economic-segments-v1.json").read_text(encoding="utf-8"))
        self.directory = {c["id"] for c in json.loads((ROOT / "data/company-directory-v1.json").read_text(encoding="utf-8"))["companies"]}

    def test_keys_are_directory_ids(self):
        self.assertEqual(self.seg["schema"], "nordl.stockwatch.company-economic-segments.v1")
        self.assertTrue(self.seg["companies"])
        for cid in self.seg["companies"]:
            self.assertIn(cid, self.directory)

    def test_segments_are_mapping_only(self):
        for cid, c in self.seg["companies"].items():
            self.assertTrue(c["segments"] or c["gaps"], cid)
            for s in c["segments"]:
                self.assertEqual(set(s), {"segment", "model", "label", "industry", "unit", "status"})
                self.assertIn(s["status"], ("ready", "partial", "blocked"))
                self.assertRegex(s["model"], r"^[a-z_]+\.[a-z_0-9]+$")
                self.assertNotRegex(s["label"].lower(), r"profit|ebitda|forecast")
        self.assertIn("No company volumes", self.seg["notice"])

    def test_energy_link_and_page_wiring(self):
        self.assertEqual(self.seg["energy_link"], "https://energy.nordl.dev/?economics_company={id}#market")
        js = (ROOT / "sw2/company-v2.js").read_text(encoding="utf-8")
        self.assertIn('econ:"data/company-economic-segments-v1.json"', js)
        page = (ROOT / "company-preview.html").read_text(encoding="utf-8")
        self.assertTrue(has_company_module(page))

    def test_company_module_validation(self):
        for key in ("2h10-intel591", "brand4"):
            self.assertTrue(has_company_module(f'<script src="sw2/company-v2.js?v={key}" type="module"></script>'))
        for src in ("", "sw2/company-v2.js", "sw2/company-v2.js?v=", "sw2/other.js?v=brand4",
                    "https://example.org/sw2/company-v2.js?v=brand4"):
            self.assertFalse(has_company_module(f'<script type="module" src="{src}"></script>'))
        self.assertFalse(has_company_module('<!-- <script type="module" src="sw2/company-v2.js?v=old"></script> -->'))


def has_company_module(html):
    from html.parser import HTMLParser
    from urllib.parse import parse_qs, urlsplit

    class Modules(HTMLParser):
        found = False

        def handle_starttag(self, tag, attrs):
            values = dict(attrs)
            if tag != "script" or values.get("type") != "module":
                return
            src = urlsplit(values.get("src") or "")
            versions = parse_qs(src.query, keep_blank_values=True).get("v", [])
            if (not src.scheme and not src.netloc and src.path == "sw2/company-v2.js"
                    and len(versions) == 1 and versions[0].strip()):
                self.found = True

    parser = Modules()
    parser.feed(html)
    parser.close()
    return parser.found


if __name__ == "__main__":
    unittest.main()
