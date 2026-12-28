"""Local preference boundaries for a fixed choice, retaining every competing action."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import json
from . import batch, timeline as t
from .capture import observation_digest

OUT=batch.HERE/'transfer.json'
PLANS={71:[('upgrade',13)],314:[('remove',0),('remove',1),('clear',None)],
       593:[('remove',0),('upgrade',4)],940:[('upgrade',35)],887:[]}
HOLDOUT=(7250,7251,7252,7253)


def scan(ep,kind):
    original=observation_digest(ep.observation())
    state=t._scalars(ep.observation(),('hp','max_hp','floor','act'))
    options={}
    points=[]
    ranges=[]
    for hp in range(1,state['max_hp']+1):
        edited=ep.copy()
        edited.set_hp(hp)
        obs=edited.observation()
        if t._scalars(obs,('hp',))['hp']!=hp:
            raise ValueError('Engine did not apply HP edit')
        winner,rows=t._policy(edited,obs,kind)
        labels={str(o['action']):o['label'] for o in rows}
        if options and labels!=options:
            raise ValueError('Different legal actions along sweep')
        options=labels
        points.append(dict(hp=hp,preferred=winner,p=[o['probability'] for o in rows]))
        if not ranges or ranges[-1]['action']!=winner:
            ranges.append(dict(low=hp,high=hp,action=winner))
        ranges[-1]['high']=hp
    if observation_digest(ep.observation())!=original:
        raise ValueError('Original state changed')
    return dict(state=state,options=options,order=list(map(int,options)),points=points,ranges=ranges)


def bundled(index):
    ep=t.replay(index)
    n=t.timeline()['nodes'][index]
    original=observation_digest(ep.observation())
    base=scan(ep,n['kind'])
    if base['points'][n['hp']-1]['preferred']!=n['preferred']:
        raise ValueError('Original choice not recovered')
    variations=[]
    for mode,slot in PLANS[index]:
        copy=ep.copy()
        if mode=='remove':
            item=copy.remove_potion(slot)
        elif mode=='clear':
            copy.clear_potions()
            item='all'
        else:
            item=copy.deck()[slot]['id']
            copy.upgrade_card(slot)
        trial=scan(copy,n['kind'])
        variations.append(dict(mode=mode,slot=slot,item=item,scan=trial,same=trial['options']==base['options']))
    if observation_digest(ep.observation())!=original:
        raise ValueError('Mutation leaked')
    return dict(index=index,observation=original,base=base,variants=variations,
                deck=ep.deck())


def independent(seed):
    ep=t.runtime()[0].episode(t.CONFIG,seed)
    prefix=[]
    first_reward=None
    route=None
    for i in range(425):
        obs=ep.observation()
        kind=t._kind(obs)
        if kind in ('map','card_reward'):
            choice,opts=t._policy(ep,obs,kind)
            labels=[o['label'] for o in opts]
            target=kind=='map' and any('精英' in x for x in labels) and any('篝火' in x for x in labels)
            reward=kind=='card_reward' and first_reward is None and len(labels)>1
            if target or reward:
                row=dict(index=i,observation=observation_digest(obs),kind=kind,scan=scan(ep,kind))
                if reward:
                    first_reward=row
                if target:
                    route=row
                    break
        else:
            mask=t._actions(ep,obs)[0]
            choice=int(t.runtime()[0].net.greedy(obs,mask))
        prefix.append(choice)
        if ep.step(choice):
            break
    return dict(seed=seed,prefix=prefix,reward=first_reward,route=route)


def main():
    runtime=t.runtime()[0].versions
    trace=t.timeline()
    key=batch.digest(Path(__file__).read_bytes().replace(b'\r\n',b'\n')+batch.signature('paired',trace).encode())
    cache=batch.CACHE/'transfer'/key
    with ProcessPoolExecutor(max_workers=4) as pool:
        jobs={}
        for k,fn in [(i,bundled) for i in PLANS]+[(s,independent) for s in HOLDOUT]:
            dest=cache/f'{k}.json'
            if not dest.exists():
                jobs[dest]=pool.submit(fn,k)
        for path,task in jobs.items():
            result=task.result()
            batch.atomic(path,batch.encode(result))
            print(path.name,flush=True)
    def load(i):
        return json.loads((cache/f'{i}.json').read_bytes())
    batch.atomic(OUT,batch.encode(dict(trace_sha256=batch.digest(batch.encode(trace)),runtime=runtime,
                rows={str(i):load(i) for i in PLANS},holdout=[load(i) for i in HOLDOUT])))


if __name__=='__main__':
    main()
