"""V2 Earth patch on the shared intelligence-map renderer (same files as nordl.dev)."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / "intelligence-map"
PATCH = ROOT / "scripts" / "patch_globe_v2.py"


class V2EarthTest(unittest.TestCase):
    def test_patch_present(self):
        js = (MAP / "globe.js").read_text(encoding="utf-8")
        css = (MAP / "map.css").read_text(encoding="utf-8")
        self.assertIn("/* NORDL-V2-EARTH */", js)
        self.assertIn("NORDL-V2-EARTH", css)
        # the bright-blue panel came from unpremultiplied output
        self.assertIn("premultipliedAlpha:true", js)
        self.assertNotIn("premultipliedAlpha:false", js)
        self.assertIn("uniform vec3 east,north,front,sun", js)
        self.assertGreater((MAP / "night.webp").stat().st_size, 10_000)

    def test_patch_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("globe.js", "map.css"):
                shutil.copyfile(MAP / name, Path(tmp) / name)
            before = {n: (Path(tmp) / n).read_bytes() for n in ("globe.js", "map.css")}
            subprocess.run([sys.executable, str(PATCH), tmp], check=True, capture_output=True)
            for n, b in before.items():
                self.assertEqual((Path(tmp) / n).read_bytes(), b, n)

    def test_night_texture_published(self):
        manifest = (ROOT / "scripts" / "public-pages-manifest-v122.json").read_text(encoding="utf-8")
        self.assertIn('"intelligence-map/night.webp"', manifest)


if __name__ == "__main__":
    unittest.main()
