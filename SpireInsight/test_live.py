"""Use isolated processes. No game process or Steam profile is opened."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from . import steam_setup as s

PY=s.DEST/'.venv/Scripts/python.exe'
FIXTURE="""
from SpireInsight import capture_steam, journal
from SpireInsight.steam_setup import DEST
from pathlib import Path
import sys
from unittest.mock import patch
out=Path(sys.argv[1])
original=capture_steam.attach
def attach(repo,output):
    original(repo,output)
    journal.attach(repo,out/'records')
with patch.object(capture_steam,'attach',side_effect=attach):
    capture_steam.protocol_fixture(DEST,out)
"""
REVIEW="""
from SpireInsight import steam_review as r, capture
from pathlib import Path
import sys
out=Path(sys.argv[1])
record,=(out/'records').glob('*.ndjson')
runtime=capture.Runtime(r.DEST,r.DEST/'models/pi3c10')
html=r.generate(record,out/'captures',runtime)
(out/'test.html').write_text(html,encoding='utf8')
"""
PANEL="""
from SpireInsight import steam_setup as s, capture, capture_steam, live_explain
from types import SimpleNamespace
import sys
from pathlib import Path
runtime=capture.Runtime(s.DEST,s.DEST/'models/pi3c10')
sys.path.insert(0,str(s.DEST/'steam-advisor'))
import live
live_explain.install(live.advisor.Advisor)
advisor=live.advisor.Advisor(None,net=runtime.net)
bundle=capture_steam.import_session(Path(sys.argv[1]),runtime)
node=bundle['node']
ep,_=capture.replay(bundle,node['id'],runtime)
gs=node['game_state']
gs.update(screen_state=dict(rest_options=gs['rest_options']),screen_type='REST',selfsts=dict(language='ZHS'))
gs['class']='IRONCLAD'
sh=SimpleNamespace(env=ep,observation=ep.observation,mask=lambda:ep.observation()['mask'][0],actions=[])
for hp in [45,40]:
    ep.set_hp(hp)
    gs['current_hp']=hp
    before=capture.live_observation_digest(ep),capture.streams(ep),ep.inputs()
    cands=[(a,m) for a,m in ep.engine_actions() if sh.mask()[a]]
    rec=advisor.recommend(sh,{'game_state':gs},'CAMPFIRE',cands,lambda _:None)
    assert advisor.last['adv']['lines']==rec['lines']==advisor._lines(rec)
    assert rec['top']==runtime.policy(ep)['preferred']
    assert before==(capture.live_observation_digest(ep),capture.streams(ep),ep.inputs())
    assert '试算' in dict(rec['explanation'])
    if hp==45:
        assert '35 血，改选休息' in dict(rec['explanation'])['试算']
    else:
        assert '对比' in dict(rec['explanation'])
advisor.close()
"""


@unittest.skipUnless(PY.is_file(),'Steam passive private build missing')
class LiveTests(unittest.TestCase):
    def test_actual_worker_waits_for_player_even_if_wire_requests_autoplay(self):
        self.execute('-c',"""
import json,io,sys,time
from contextlib import redirect_stdout
from unittest.mock import Mock
from SpireInsight import passive,steam_setup as s
sys.path.insert(0,str(s.DEST/'steam-advisor'))
import live
passive.install()
link=object.__new__(live.Live)
link.messages=Mock()
link.t0=time.monotonic()
link.log=Mock()
link.zh=True
link.overlay=Mock()
link.run_id=(42,20,'ironclad')
link.closed=False
link.canons={}
def state(floor):
    return link._take((time.monotonic(),json.dumps(dict(game_state=dict(floor=floor,selfsts=dict(autoplay=True))))))
link.last=state(1)
link.recv=Mock(side_effect=[state(1),state(2)])
out=io.StringIO()
with redirect_stdout(out):
    link.send('choose 0')
    try:
        live.agent.Link.send(link,'play 1 0')
    except RuntimeError:
        pass
    else:
        raise AssertionError('outbound action allowed')
assert out.getvalue().splitlines()==['state','state']
assert link.pending['game_state']['floor']==2 and link.overlay.called
""")

    def execute(self,*args):
        result=subprocess.run([PY,'-X','utf8',*args],cwd=s.ROOT,capture_output=True,
                              encoding='utf8',timeout=70)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        return result.stdout

    def test_isolated_stage_and_worker(self):
        if not s.paths()['game_jar'].is_file():
            self.skipTest('Local Steam game not found')
        s.verify_files(installed=False)
        fields=s.DEST/'steam-advisor/canonical_fields.json'
        before=fields.read_bytes() if fields.exists() else None
        self.assertIn('Restore profile',self.execute('-m','SpireInsight.steam_setup','stage'))
        self.assertEqual(fields.read_bytes() if fields.exists() else None,before)
        self.assertIn('passive guard ready',self.execute('-I',s.DEST/'steam-advisor/live.py','--check-only'))
        support=(s.DEST/'steam-advisor/SteamSupport.java').read_text('utf8')
        self.assertEqual(support,s.support(s.upstream('SteamSupport.java')))
        self.assertEqual(support.count('CommunicationMod.queueCommand('),1)
        for key in ['Keys.F9','Keys.F10','Keys.P)','singleStep','buttonEffect','click Left']:
            self.assertNotIn(key,support)

    def test_separate_worker_and_review(self):
        with tempfile.TemporaryDirectory(dir=s.PRIVATE) as d:
            self.execute('-c',FIXTURE,d)
            path,=(Path(d)/'captures').glob('*.json')
            self.execute('-c',PANEL,path)
            bundle=json.loads(path.read_bytes())
            self.assertEqual(bundle['source']['kind'],'steam-protocol-fixture')
            self.assertIsNotNone(bundle['node']['record'])
            self.execute('-c',REVIEW,d)
            html=(Path(d)/'test.html').read_text('utf8')
            self.assertIn('同版本独立重放已核对',html,html[-1400:])
            self.assertIn('世界 70004',html)
            self.assertIn('与建议分歧',html)
            bundle['node']['record']['seq']=1
            path.write_text(json.dumps(bundle))
            self.execute('-c',REVIEW,d)
            html=(Path(d)/'test.html').read_text('utf8')
            self.assertNotIn('同版本独立重放已核对',html)
            self.assertIn('篝火证据无法核对',html)
