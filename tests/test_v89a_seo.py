"""Guard the production SEO manifest and canonical metadata."""
import json
import re
from collections import Counter
from urllib.parse import urljoin, urlsplit
import unittest
from pathlib import Path
from html.parser import HTMLParser
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
HOST = "https://stocks.nordl.dev/"
PAGES = ["index.html","workspace.html","welcome.html","terminal.html","stocks.html","compare.html","news.html","calendar.html","spreads.html","shipping.html","commodities.html","shorts.html","intelligence.html","directory.html","price-history.html","research.html","health.html","data-products.html"]

class Head(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_head = False
        self.canonicals = []
        self.robots = []
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "head":
            self.in_head = True
        if self.in_head and tag == "link" and attrs.get("rel", "").lower() == "canonical":
            self.canonicals.append(attrs.get("href"))
        if self.in_head and tag == "meta" and attrs.get("name", "").lower() in ("robots", "googlebot"):
            self.robots.append(attrs.get("content", "").lower())
    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False

class HomeLinks(HTMLParser):
    """Distinguish the fallback menu from anchors that survive its replacement."""
    def __init__(self):
        super().__init__()
        self.fallback = []
        self.persistent = []
        self.classic = []
        self.in_classic = self.in_footer = False
        self.in_menu = False
        self.has_menu = self.has_script = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "footer":
            self.in_footer = True
        if tag == "nav" and attrs.get("id") == "classic-pages" and self.in_footer:
            self.in_classic = True
        if tag == "nav" and "data-sw2-menu" in attrs:
            self.in_menu = self.has_menu = True
        if tag == "script" and attrs.get("src", "").split("?")[0] == "sw2/menu-v2.js":
            self.has_script = True
        if tag == "a" and attrs.get("href"):
            if self.in_classic and not self.in_menu:
                self.classic.append(attrs["href"])
            else:
                (self.fallback if self.in_menu else self.persistent).append(attrs["href"])

    def handle_endtag(self, tag):
        if tag == "nav":
            self.in_menu = self.in_classic = False
        if tag == "footer":
            self.in_footer = False


def menu_links(source):
    # Read the two literal tables only. Do not execute the script or count DESC links.
    def table(name):
        match = re.search(r"\bvar\s+" + name + r"\s*=\s*(.*?);", source, re.S)
        if not match:
            raise ValueError("Missing menu table " + name)
        return json.loads(re.sub(r",\s*]$", "]", match.group(1).strip()))

    successors = table("successors")
    return [successors.get(link[1], link[1]) for _, links in table("MENU") for link in links]


def routes(links):
    # Fragments share a document. Keep queries distinct and map the homepage alias.
    counts = Counter()
    for href in links:
        url = urlsplit(urljoin(HOST, href))
        if (url.scheme, url.netloc) != ("https", urlsplit(HOST).netloc):
            continue
        page = url.path.removeprefix("/") or "index.html"
        counts[page + ("?" + url.query if url.query else "")] += 1
    return counts


def audit(links):
    counts = routes(links)
    return {
        "eligible": sorted(set(counts).intersection(PAGES)),
        "gaps": sorted(set(PAGES).difference(counts)),
        "outside": sorted(set(counts).difference(PAGES)),
        "repeated": {page: n for page, n in counts.items() if n > 1},
    }


class TestDiscovery(unittest.TestCase):
    def test_eligible_and_withheld_examples(self):
        report = audit(["/", "index.html#news", "./stocks.html", "company-preview.html",
                        "news-preview.html#top", "stocks.html?view=demo", "https://example.org/news.html"])
        self.assertEqual(report["eligible"], ["index.html", "stocks.html"])
        self.assertEqual(report["outside"], ["company-preview.html", "news-preview.html", "stocks.html?view=demo"])
        self.assertEqual(report["repeated"], {"index.html": 2})
        self.assertIn("news.html", report["gaps"])

    def test_home_and_successor_routes(self):
        home = HomeLinks()
        home.feed((ROOT / "index.html").read_text(encoding="utf-8"))
        self.assertTrue(home.has_menu and home.has_script)
        source = (ROOT / "sw2/menu-v2.js").read_text(encoding="utf-8")
        self.assertRegex(source, r"if\s*\(fresh\.length\)\s*\{\s*canonicalizeMenu\(\)")
        self.assertIn("nav.innerHTML = MENU.map", source)
        menu = menu_links(source)
        self.assertEqual(len(menu), len(set(menu)), "duplicate exact menu destinations")
        # The footer should fill only the gaps left by the menu replacement.
        original = audit(home.persistent + menu)
        self.assertEqual(original["eligible"], ["health.html", "index.html", "workspace.html"])
        self.assertEqual(audit(home.persistent + home.fallback)["gaps"],
                         ["data-products.html", "news.html", "terminal.html", "welcome.html"])
        self.assertEqual(len(home.classic), 15)
        self.assertCountEqual(home.classic, original["gaps"])
        persistent = home.persistent + home.classic
        fallback = audit(persistent + home.fallback)
        modeled = audit(persistent + menu)
        for report in (audit(persistent), fallback, modeled):
            self.assertEqual(report["gaps"], [])
            self.assertCountEqual(report["eligible"], PAGES)
        print(json.dumps({"fallback": fallback, "with_menu": modeled}, sort_keys=True))
        self.assertEqual(len(modeled["outside"]), 28)
        self.assertEqual(audit(menu)["repeated"], {"index.html": 5, "themes-v2.html": 2})
        for preview in ("company-preview.html", "news-preview.html"):
            self.assertIn(preview, modeled["outside"])
            self.assertNotIn(preview, PAGES)


class TestPublicSEO(unittest.TestCase):
    def test_sitemap_is_exact_public_allowlist(self):
        root = ET.parse(ROOT / "sitemap.xml").getroot()
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        self.assertEqual(root.tag, "{http://www.sitemaps.org/schemas/sitemap/0.9}urlset")
        urls = [e.text for e in root.findall("s:url/s:loc", ns)]
        self.assertEqual(urls, [HOST + ("" if p == "index.html" else p) for p in PAGES])
        self.assertEqual(len(set(urls)), len(urls))
    def test_each_public_page_has_one_matching_canonical(self):
        for page in PAGES:
            with self.subTest(page=page):
                parser = Head()
                parser.feed((ROOT / page).read_text(encoding="utf-8"))
                self.assertEqual(parser.canonicals, [HOST + ("" if page == "index.html" else page)])
                self.assertFalse(any("noindex" in r or "none" in r for r in parser.robots))
    def test_robots_advertise_sitemap_and_allow_crawling(self):
        self.assertEqual((ROOT / "robots.txt").read_text(encoding="utf-8"), "User-agent: *\nAllow: /\n\nSitemap: " + HOST + "sitemap.xml\n")

if __name__ == "__main__":
    unittest.main()
