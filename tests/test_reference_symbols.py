import json
import sys
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from scan import reference_symbols


class Symbols(unittest.TestCase):
    def test_exact_id_mapping(self):
        refs = reference_symbols(ROOT)
        self.assertEqual(len(refs),74)
        self.assertEqual(len({r["symbol"] for r in refs.values()}),74)
        self.assertEqual(sum(r["mic"]=="XOSL" for r in refs.values()),35)
        self.assertEqual(refs["registry:XCSE:BBG000PRFV16"]["symbol"],"PEG.CO")
        self.assertEqual(refs["registry:XOSL:BBG00BVLQCB7"]["segment"],"MERK")
        for row in refs.values():
            self.assertTrue(row["symbol"].endswith({"XOSL":".OL","XSTO":".ST","XCSE":".CO","XHEL":".HE","XAMS":".AS"}[row["mic"]]))
            self.assertNotIn("close",row)
