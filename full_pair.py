"""One paired continuation through the whole run, using the same greedy network."""
from pathlib import Path
import json
import os,sys
os.environ['OPENBLAS_NUM_THREADS']='1'
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base/'Apotheosis-1.8.1/python'))
from sts_bridge.net import Net
from sts_env._native import EnvEpisode
n=Net.load(base/'Apotheosis-1.8.1/models/pi3c10')
data=json.loads((base/'experiment.json').read_text())
t=EnvEpisode(data['config'],data['seed'])
for a in data['prefix']:t.step(a)
t.set_hp(40)
pair=data['pairs'][0]
t.determinize(pair['seed'])
result={}
for label in ('rest','smith'):
    e=t.copy()
    actions=pair[label]['actions'].copy()
    for a in actions:e.step(a)
    assert int(e.observation()['scalars'][0,4])==pair[label]['hp']
    floors={}
    while not e.done and len(actions)<6000:
        obs=e.observation()
        floor,hp=map(int,obs['scalars'][0,3:5])
        floors.setdefault(floor,hp)
        a=int(n.greedy(obs))
        actions.append(a)
        e.step(a)
    result[label]=dict(terminal=e.terminal,steps=len(actions),entry_hp=floors,actions=actions)
    print(label,e.terminal,len(actions),max(floors),flush=True)
(base/'full-pair.json').write_text(json.dumps(dict(world=pair['seed'],outcomes=result),indent=2))

