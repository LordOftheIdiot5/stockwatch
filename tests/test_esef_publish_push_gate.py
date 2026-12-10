import unittest,subprocess,tempfile,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
WF=ROOT/".github/workflows/esef-public-fundamentals.yml"
class PushGateTests(unittest.TestCase):
    def test_actual_shell_gate(self):
        text=WF.read_text()
        start=text.index("          pushed=0")
        end=text.index("          gh workflow run pages.yml --ref main",start)+len("          gh workflow run pages.yml --ref main")
        body="\n".join(line[10:] for line in text[start:end].splitlines())
        for successes, expected_pushes, dispatched in [(1,1,True),(3,3,True),(0,5,False)]:
            with self.subTest(successes=successes),tempfile.TemporaryDirectory() as td:
                env=dict(os.environ,STATE=td,SUCCESS=str(successes))
                prefix='''git() {
  if [ "$1" = push ]; then
    n=0; [ ! -f "$STATE/count" ] || n=$(cat "$STATE/count")
    n=$((n+1)); echo "$n" > "$STATE/count"
    [ "$n" = "$SUCCESS" ]
  elif [ "$1" = pull ]; then
    echo pull >> "$STATE/pulls"
    return 0
  else return 99; fi
}
gh() { echo dispatch > "$STATE/dispatch"; }
'''
                result=subprocess.run(["bash","-eu","-c",prefix+"\n"+body],env=env,capture_output=True,text=True)
                self.assertEqual(int((Path(td)/"count").read_text()),expected_pushes)
                self.assertEqual((Path(td)/"dispatch").exists(),dispatched)
                self.assertEqual(result.returncode==0,dispatched)
                pulls=Path(td)/"pulls"
                self.assertEqual(len(pulls.read_text().splitlines()) if pulls.exists() else 0,expected_pushes-1)
if __name__=="__main__":unittest.main()
