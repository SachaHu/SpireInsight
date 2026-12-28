"""#314, 43 HP. Stop at the first floor-26 map decision, before moving."""
import json
from pathlib import Path
from . import timeline as t, strategy
from .capture import observation_digest

OUT=Path(__file__).with_suffix('.json')


def branch(ep,first,target=26,*,recorded=None,visible=None):
    from sts_bridge.shadow import network_mask
    from sts_env.layout import VERBS
    runtime,schema,layout,names=t.runtime()
    result=dict(path=[],actions=[],potions=[],stop='limit',end=None)
    for i in range(201):
        obs=ep.observation()
        s=t._scalars(obs,('act','floor','hp','max_hp','gold'))
        state=strategy._state(obs,schema,names)
        if visible is not None:
            visible.append([i,s['floor'],s['hp']])
        s.update(relics=[names['relic'][int(r[0])-1] for r in obs['relics'][0] if r[0]],
                 belt=list(state['potions'].values()),kind=t._kind(obs))
        if not i:
            result['start']=s
        if not result['path'] or result['path'][-1]['floor']!=s['floor']:
            result['path'].append(dict(floor=s['floor'],room=state['room'],enemies=state['enemies'],
                                       node=[j for j,r in enumerate(obs['map'][0]) if int(r[2])&2]))
        if s['floor']>target:
            result['stop']='missed_boundary'
            break
        if s['floor']==target and s['kind']=='map':
            result.update(stop='boundary',end=s)
            break
        if i==200:
            break
        action=first if not i else (recorded[i] if recorded is not None else
                                    int(runtime.net.greedy(obs,network_mask(ep,obs['mask'][0]))))
        verb=VERBS[layout['verb'][action]]
        if verb in ('USE_POTION','DISCARD_POTION'):
            slot=int(layout['src_row'][action])
            result['potions'].append([i,s['floor'],verb,state['potions'][slot]])
        result['actions'].append(action)
        if ep.step(action):
            terminal,cut,_=t._finish(ep,s['act'])
            result['stop']=cut or terminal
            break
    return result


def compare(a,b,act=2,target=26):
    x,y=a['end'],b['end']
    match=dict(path_match=a['path']==b['path'],
               enemy_match=[[r['floor'],r['enemies']] for r in a['path'] if r['enemies']]==
                           [[r['floor'],r['enemies']] for r in b['path'] if r['enemies']])
    if not all(r['stop']=='boundary' and z and (z['act'],z['floor'],z['kind'])==(act,target,'map')
               for r,z in ((a,x),(b,y))):
        return dict(match,route_delta=None)
    def metrics(r):
        return [r['end']['hp'],sum(p[2]=='USE_POTION' for p in r['potions']),
                len(r['end']['relics'])-len(r['start']['relics'])]
    return dict(match,route_delta=[u-v for u,v in zip(metrics(a),metrics(b))])


def run():
    root=t.replay(314)
    from sts_bridge.winif import world_seeds
    root.set_hp(43)
    spec=dict(runtime=t.timeline()['runtime'],source=observation_digest(root.observation()),
              worlds=list(map(str,world_seeds(8314,314,3))),columns=['hp','explicit_uses','net_relics'])
    data=json.loads(OUT.read_bytes()) if OUT.exists() else dict(spec=spec,pairs={})
    if data['spec']!=spec:
        raise ValueError('Trial version changed')
    for fire in (True,False):
        base=root.copy()
        if not fire and base.remove_potion(1)!='Fire Potion':
            raise ValueError('Unexpected belt')
        for w in spec['worlds']:
            key=f'{fire}/{w}'
            if key in data['pairs']:
                continue
            world=base.copy()
            world.determinize(int(w))
            if observation_digest(world.observation())!=observation_digest(base.observation()):
                raise ValueError('Visible change')
            a,b=[branch(world.copy(),move) for move in (208,207)]
            data['pairs'][key]=dict(elite=a,rest=b,**compare(a,b))
            tmp=OUT.with_suffix('.tmp')
            tmp.write_text(json.dumps(data,ensure_ascii=False,indent=1),encoding='utf8')
            tmp.replace(OUT)
            print(key,a['stop'],b['stop'],compare(a,b))


if __name__=='__main__':
    run()
