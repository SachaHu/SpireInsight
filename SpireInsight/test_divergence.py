"""The installed worker's agent adapter follows a synthetic, deliberately different click."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from .test_live import PY,REVIEW
from . import steam_setup as s

SCRIPT="""
import sys
from pathlib import Path
from SpireInsight import capture_steam,journal
from SpireInsight.steam_setup import DEST
sys.path.insert(0,str(DEST/'python'))
from sts_bridge import agent,seeds
from sts_bridge.tests.fake_game import FakeGame
out=Path(sys.argv[1])
capture_steam.attach(DEST,out/'captures')
journal.attach(DEST,out/'records')

class Finished(Exception):pass

def click(g,command):
    if command.startswith('wait ') and not g.autoplay and not g.human_inputs:
        return 'end'

class FirstTurn(FakeGame):
    def current(self):
        if self.ep and 'end' in self.ep.legal:
            self.autoplay=False
        return super().current()
    def send(self,command):
        if list((out/'records').glob('*.branches/*.json.gz')):
            raise Finished()
        if len(self.sent)>100 or (self.human_inputs and len(self.sent)>30):
            raise RuntimeError(str(self.logs[-6:]))
        super().send(command)
g=FirstTurn(stop='none',mod=24,human=click,final_act=True)
job=dict(mode='shadow',seed=seeds.get_string(42),seed_long=42,ascension=20,policy='net',
         model=str(DEST/'models/pi3c10'),fps=60,pause=0,out=str(out),predict=False,stop='none',
         final_act=True,advisor=True,advisor_win=False)
try:
    agent.run_shadow(job,g)
except Finished:
    pass
else:
    raise RuntimeError(str(g.logs[-5:]))
"""


@unittest.skipUnless(PY.is_file(),'Private runtime required')
class DivergenceTest(unittest.TestCase):
    def test_branch(self):
        def run(code):
            res=subprocess.run([PY,'-X','utf8','-c',code,d],capture_output=True,encoding='utf8',timeout=55)
            self.assertEqual(res.returncode,0,res.stdout+res.stderr)
        with tempfile.TemporaryDirectory(dir=s.PRIVATE) as d:
            root=Path(d)
            run(SCRIPT)
            path,=(root/'records').glob('*.ndjson')
            events=[json.loads(line) for line in path.read_text('utf8').splitlines()]
            act=next(e for e in events if e.get('branch_digest'))
            self.assertFalse(act['agrees'])
            self.assertEqual(act['input'],'end')
            run(REVIEW)
            html=(root/'test.html').read_text('utf8')
            self.assertIn('推定操作后',html,html[-750:])
            self.assertNotIn('resyncs',html)
            packet,=(root/'records').glob('*.branches/*.json.gz')
            packet.write_bytes(packet.read_bytes()[:-5])
            run(REVIEW)
            self.assertIn('分歧快照校验失败',(root/'test.html').read_text('utf8'))
