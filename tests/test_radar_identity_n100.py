import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from radar_identity_n100 import review,valid_isin
class Test(unittest.TestCase):
 def test_isin(self):
    self.assertTrue(valid_isin("NO0003054108"));self.assertFalse(valid_isin("NO0003054109"))
 def test_alias_no_merge(self):
    d=review([("baseline",[{"id":"ref:XOSL:MOWI","name":"Mowi","mic":"XOSL","isin":"NO0003054108"}])],{"XOSL:MOWI":{}})
    self.assertEqual(d["unmatchedEvidenceAliases"][0]["candidateListingIds"],["ref:XOSL:MOWI"])
    self.assertEqual(d["automaticallyMerged"],0)
 def test_same_name_not_joined(self):
    d=review([("a",[{"id":"A","name":"Same"},{"id":"B","name":"Same"}])],{"Same":{}})
    self.assertEqual(d["micSymbolCandidateGroups"],[]);self.assertEqual(d["unmatchedEvidenceAliases"][0]["candidateListingIds"],[])
 def test_duplicate_symbol_separate_share_class(self):
    d=review([("a",[{"id":"grid:XZAG:KODT","mic":"XZAG","name":"KODT"},{"id":"grid:XZAG:KODT2","mic":"XZAG","name":"KODT"}])],{})
    self.assertEqual(d["micSymbolCandidateGroups"],[])
if __name__=="__main__":unittest.main()
