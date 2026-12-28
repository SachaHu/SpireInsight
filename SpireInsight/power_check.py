"""First chosen power in fresh runs, versus the top distinct alternative."""
from concurrent.futures import ProcessPoolExecutor
import json
from . import batch, timeline as t, decisions, paired
from .capture import observation_digest

OUT=batch.HERE/'power_check.json'
SEEDS=range(8350,8356)


def run(seed):
    ep=t.runtime()[0].episode(t.CONFIG,seed)
    from sts_bridge.winif import world_seeds
    from sts_env.layout import VERBS
    layout=t.runtime()[2]
    prefix=[]
    for i in range(220):
        obs=ep.observation()
        kind=t._kind(obs)
        mask=t._actions(ep,obs)[0]
        chosen=int(t.runtime()[0].net.greedy(obs,mask))
        if kind=='combat_turn' and VERBS[layout['verb'][chosen]]=='PLAY':
            preferred,options=t._policy(ep,obs,kind)
            if chosen!=preferred:
                raise ValueError('Preference mismatch')
            node=dict(chosen=chosen,preferred=preferred,options=options,kind=kind)
            other=paired.alternative(node)
            if other is not None:
                d=decisions.explain(ep,node)
                if d['evidence']['action']['card']['type']=='POWER':
                    return dict(seed=seed,prefix=prefix,observation=observation_digest(obs),
                                a=chosen,b=other,labels=d['labels'],start=paired.resources(obs),
                                pairs=[t._world(ep,w,chosen,other,True,t.SHORT_STEPS)
                                       for w in world_seeds(91644,seed,3)])
        prefix.append(chosen)
        if ep.step(chosen):
            break
    return dict(seed=seed,prefix=prefix,excluded=True)


if __name__=='__main__':
    with ProcessPoolExecutor(max_workers=3) as pool:
        rows=list(pool.map(run,SEEDS))
    batch.atomic(OUT,batch.encode(dict(runtime=t.runtime()[0].versions,rows=rows)))
