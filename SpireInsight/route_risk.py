"""Replay archived actions without making new decisions. Measure only visible states."""
import json
from .route_trial import OUT, t, branch, observation_digest
from .route_notes import attach

RISK=OUT.with_name('route_risk.json')


def measure():
    note={'evidence':{}}
    attach(note,t.timeline()['runtime'],risk=False)
    raw=note['evidence']['routes']
    root=t.replay(314)
    root.set_hp(43)
    if observation_digest(root.observation())!=raw['spec']['source']:
        raise ValueError('Wrong root')
    trials=[]
    for use_fire in (True,False):
        base=root.copy()
        if not use_fire and base.remove_potion(1)!='Fire Potion':
            raise ValueError('Wrong belt')
        for w in raw['spec']['worlds']:
            trials.append((base,w,raw['pairs'][f'{use_fire}/{w}'],26))
    data=json.loads(OUT.with_name('transfer.json').read_bytes())
    for seed in (7251,7253):
        row,=[r for r in data['holdout'] if r['seed']==seed]
        ep=t.runtime()[0].episode(t.CONFIG,seed)
        for action in row['prefix']:
            if ep.step(action):
                raise ValueError('Prefix ended')
        if observation_digest(ep.observation())!=row['route']['observation']:
            raise ValueError('Holdout source changed')
        ep.set_hp(43)
        for p in raw[str(seed)]:
            if observation_digest(ep.observation())!=p['source']:
                raise ValueError('Different intervention')
            trials.append((ep,p['world'],p,p['target']))
    result=[]
    for base,w,p,target in trials:
        world=base.copy()
        world.determinize(int(w))
        if observation_digest(world.observation())!=observation_digest(base.observation()):
            raise ValueError('Visible change')
        row=dict(world=w)
        for side in ('elite','rest'):
            visible=[]
            actions=p[side]['actions']
            replay=branch(world.copy(),actions[0],target,recorded=actions,visible=visible)
            if replay!=p[side]:
                raise ValueError(f'Cannot reproduce {w} {side}')
            row[side]=min(visible,key=lambda x:x[2])
        result.append(row)
    return result


if __name__=='__main__':
    RISK.write_text(json.dumps(measure(),indent=2),encoding='utf8')
