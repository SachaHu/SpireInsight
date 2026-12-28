"""Replay short branches without a second policy inference. Label every sampled step."""
from . import timeline as t
from .paired import resources
from .capture import observation_digest


def describe(branch, ep):
    sequence = []
    for pos,action in enumerate(branch['actions']):
        obs=ep.observation()
        _,legal,commands=t._actions(ep,obs)
        if action not in legal:
            raise ValueError('illegal sampled action')
        label=t._label(action,commands[action],obs,t._kind(obs))
        act=t._scalars(obs,('act',))['act']
        done=ep.step(action)
        after=resources(ep.observation()) if not done else None
        if pos==0 and after!=branch['first']:
            raise ValueError('first step mismatch')
        if done:
            outcome,cut,won=t._finish(ep,act)
            if (outcome,cut or 'terminal',won)!=(branch['terminal'],branch['stop'],branch['won']):
                raise ValueError('terminal mismatch')
        sequence.append(dict(action=action,label=label,after=after))
    if after!=branch['end']:
        raise ValueError('sampled endpoint mismatch')
    if after is not None:
        branch['roster'] = [[int(r[0]),int(r[1])] for r in ep.observation()['monsters'][0] if r[0]]
    return sequence


def attach(trace, rows):
    ep=t.replay(0,trace)
    from sts_bridge.winif import world_seeds
    for n,result in zip(trace['nodes'],rows,strict=True):
        t._check_node(ep,n['index'],n)
        pairs=result['pairs']
        seeds=world_seeds(t.SAMPLING_SEED,n['index'],len(pairs))
        for p,seed in zip(pairs,seeds,strict=True):
            if str(seed)!=p['seed']:
                raise ValueError('incorrect counterfactual world')
            world=ep.copy()
            world.determinize(seed)
            if observation_digest(world.observation())!=n['observation']:
                raise ValueError('root mismatch')
            for side in ('a','b'):
                p[side]['sequence']=describe(p[side],world.copy())
        ep.step(n['chosen'])
