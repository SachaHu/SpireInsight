"""Offline Ironclad A20H experiment. Run from this directory using the project venv."""
import os, sys, json, time, statistics
from pathlib import Path
os.environ['OPENBLAS_NUM_THREADS']='1'
root=Path(__file__).resolve().parent
repo=root/'Apotheosis-1.8.1'
sys.path.insert(0,str(repo/'python'))
from sts_bridge.net import Net,greedy_action
from sts_env._native import EnvEpisode
from importlib.metadata import version
import numpy as np
assert version('self-sts-engine')=='1.8.1'
start=time.monotonic()
net=Net.load(repo/'models/pi3c10')
cfg=dict(sts=dict(episode='run',neow_fraction=1.,neow_ascension=20,final_act=True))
e=EnvEpisode(cfg,42)
def state(t):
    return list(map(int,t.observation()['scalars'][0,:6]))
def policy(t):
    logits=net.logits(t.observation())
    w=np.exp(logits.astype(float)-logits.max())
    return int(greedy_action(logits)),float(w[207]/w.sum()),float(w[208]/w.sum())
prefix=[]
while state(e)[0]!=13:
    a=int(net.greedy(e.observation()))
    prefix.append(a)
    if e.step(a): raise RuntimeError('No campfire')
assert state(e)[3:]==[7,73,75] and len(prefix)==92
original=e.observation()
assert list(original['options'][0,:2,1])==[1,2]
def edit(h):
    t=e.copy()
    t.set_hp(h)
    assert state(t)[4]==h and t.deck()==e.deck()
    return t
sweep={h:policy(edit(h)) for h in range(1,76)}
changes=[h for h in range(2,76) if sweep[h][0]!=sweep[h-1][0]]
print('switches',changes,'40/41',sweep[40],sweep[41],flush=True)
variants={}
for op in ['upgrade','remove','add']:
    t=edit(40)
    k=next(i for i,c in enumerate(t.deck()) if c['id']=='Shockwave')
    if op=='upgrade': t.upgrade_card(k)
    if op=='remove': t.remove_card(k)
    if op=='add': t.add_card('Shockwave',0)
    variants[op]=[len(t.deck()),policy(t)]
print('Shockwave edits',variants,flush=True)
def rollout(world,a):
    t=world.copy()
    t.step(a)
    actions=[a]
    entry=None
    for _ in range(400):
        kind,_,_,floor,hp,_=state(t)
        if entry is not None and kind==9:
            return dict(entry=entry,hp=hp,floor=floor,actions=actions,terminal=None)
        if entry is None and kind==1:
            entry=hp
            assert floor==8
            assert hp==(62 if a==207 else 40)
            assert any(c['id']=='Shockwave' and c['upgrades']==1 for c in t.deck())==(a==208)
        move=int(net.greedy(t.observation()))
        actions.append(move)
        if t.step(move):
            return dict(entry=entry,hp=None,floor=floor,actions=actions,terminal=t.terminal)
    raise RuntimeError('rollout limit')
pairs=[]
for seed in range(101,117):
    t=edit(40)
    t.determinize(seed)
    r=rollout(t,207)
    u=rollout(t,208)
    pairs.append(dict(seed=seed,rest=r,smith=u))
    print(seed,r['hp'],u['hp'],flush=True)
assert all(np.array_equal(v,e.observation()[k]) for k,v in original.items())
assert policy(e)==sweep[73]
data=dict(model='pi3c10',engine=version('self-sts-engine'),numpy=np.__version__,seed=42,config=cfg,prefix=prefix,deck=e.deck(),state=state(e),sweep=sweep,switches=changes,variants=variants,pairs=pairs,seconds=time.monotonic()-start)
(root/'experiment.json').write_text(json.dumps(data,indent=2))
print('elapsed',data['seconds'])

