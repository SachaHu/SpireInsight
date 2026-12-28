"""Extend the three fixed seed-42 Shockwave pairs from the draft experiment."""
import json
from concurrent.futures import ProcessPoolExecutor
from . import batch, draft_study as study, timeline as t
from .capture import observation_digest

OUTPUT=batch.HERE/'draft_terminal.json'


def extend(pair):
    ep,row=study.first_reward(42)
    if len(row['prefix'])!=15 or row['card']['id']!='Shockwave':
        raise ValueError('Unexpected first reward')
    ep.determinize(int(pair['world']))
    if observation_digest(ep.observation())!=row['observation']:
        raise ValueError('Public root changed')
    result=dict(world=pair['world'])
    from sts_bridge.shadow import network_mask
    policy=t.runtime()[0].net
    for k in 'ab':
        root=ep.copy()
        prefix=pair[k]['actions']
        for a in prefix:
            root.step(a)
        if study.paired.resources(root.observation())!=pair[k]['combats'][-1]['end']:
            raise ValueError('Branch not reproduced at third combat')
        actions=[]
        stops=[]
        outcome=dict(stop='limit',won=None,actions=actions,resources=stops)
        for _ in range(t.MAX_STEPS-len(prefix)):
            obs=root.observation()
            state=t._scalars(obs,t.RESOURCES)
            if not stops or stops[-1]['floor']!=state['floor']:
                stops.append(state)
            move=int(policy.greedy(obs,network_mask(root,obs['mask'][0])))
            actions.append(move)
            if root.step(move):
                terminal,cut,won=t._finish(root,state['act'])
                outcome.update(stop=cut or terminal,won=won)
                break
        result[k]=outcome
    return result


def main():
    data=json.loads(study.OUTPUT.read_bytes())
    if data['runtime']!=t.runtime()[0].versions:
        raise ValueError('Different simulator')
    case=next(r for r in data['cases'] if r['seed']==42)
    with ProcessPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(extend,case['pairs']))
    for p in results:
        print(p['world'],p['a']['stop'],p['b']['stop'])
    batch.atomic(OUTPUT,batch.encode(dict(case_sha=batch.digest(batch.encode(case)),pairs=results)))


if __name__=='__main__':
    main()
