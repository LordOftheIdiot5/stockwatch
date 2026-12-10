import os, subprocess, tempfile, unittest
from pathlib import Path
BODY=Path(__file__).with_name('publisher-body.sh').read_text()
STUB='''git() {
 if [ "$1" = push ]; then
   echo push >> "$STATE/log"
   n=$(grep -c '^push$' "$STATE/log")
   if [ "$n" = "$SUCCESS" ]; then
     echo pushed >> "$STATE/log"
     if [ "$INTERRUPT" = 1 ]; then exit 130; fi
     return 0
   fi
   return 1
 elif [ "$1" = pull ]; then
   echo rebase >> "$STATE/log"
   return "$REBASE_RC"
 else return 99; fi
}
gh() { echo dispatch >> "$STATE/log"; return "$GH_RC"; }
'''
class Gate(unittest.TestCase):
 def run_case(self,success='1',rebase='0',interrupt='0',gh='0',repeat=1):
  with tempfile.TemporaryDirectory() as t:
   e=dict(os.environ,STATE=t,SUCCESS=success,REBASE_RC=rebase,INTERRUPT=interrupt,GH_RC=gh)
   results=[]
   for _ in range(repeat):
    if repeat>1 and (Path(t)/'log').exists():
     previous=(Path(t)/'log').read_text(); (Path(t)/'log').unlink()
    else: previous=''
    r=subprocess.run(['bash','-eu','-c',STUB+'\n'+BODY],env=e,capture_output=True,text=True)
    results.append(r.returncode)
    if previous: (Path(t)/'log').write_text(previous+(Path(t)/'log').read_text())
   return results,(Path(t)/'log').read_text().splitlines()
 def test_first_success(self):
  rc,log=self.run_case(); self.assertEqual(rc,[0]); self.assertEqual(log,['push','pushed','dispatch'])
 def test_retry(self):
  rc,log=self.run_case(success='3'); self.assertEqual(rc,[0]); self.assertEqual(log.count('push'),3); self.assertEqual(log.count('dispatch'),1)
 def test_all_fail(self):
  rc,log=self.run_case(success='0'); self.assertNotEqual(rc,[0]); self.assertEqual(log.count('push'),5); self.assertNotIn('dispatch',log)
 def test_failed_rebase(self):
  rc,log=self.run_case(success='3',rebase='1'); self.assertNotEqual(rc,[0]); self.assertEqual(log,['push','rebase'])
 def test_negative_control_interrupted_after_push(self):
  rc,log=self.run_case(interrupt='1'); self.assertEqual(rc,[130]); self.assertEqual(log,['push','pushed'])
 def test_negative_control_dispatch_ambiguous(self):
  rc,log=self.run_case(gh='1'); self.assertNotEqual(rc,[0]); self.assertIn('dispatch',log)
 def test_negative_control_duplicate_replay(self):
  rc,log=self.run_case(repeat=2); self.assertEqual(rc,[0,0]); self.assertEqual(log.count('dispatch'),2)
