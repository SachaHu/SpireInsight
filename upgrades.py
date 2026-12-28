from pathlib import Path
import os,sys,json
os.environ['OPENBLAS_NUM_THREADS']='1'
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base/'Apotheosis-1.8.1/python'))
from sts_bridge.net import Net,greedy_action
from sts_env._native import EnvEpisode
import numpy as np
n=Net.load(base/'Apotheosis-1.8.1/models/pi3c10')
data=json.loads((base/'experiment.json').read_text())
t=EnvEpisode(data['config'],data['seed'])
for a in data['prefix']:t.step(a)
assert t.deck()==data['deck']
out={}
for i,card in enumerate(t.deck()):
    if not card['can_upgrade']:continue
    if card['id'] in out:continue
    e=t.copy()
    e.upgrade_card(i)
    seq=[]
    for hp in range(1,76):
        e.set_hp(hp)
        logits=n.logits(e.observation())
        w=np.exp(logits.astype(float)-logits.max())
        seq.append([hp,int(greedy_action(logits)),float(w[207]/w.sum())])
    out[card['id']]=seq
    print(card['id'],[x[:2] for j,x in enumerate(seq) if not j or x[1]!=seq[j-1][1]],round(seq[39][2],4),flush=True)
assert abs(out['Shockwave'][39][2]-data['variants']['upgrade'][1][1])<1e-6
(base/'upgrades.json').write_text(json.dumps(out,indent=2))
