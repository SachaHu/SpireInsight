"""Does the policy's first card choice pay off by the third combat?"""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import json
from . import timeline as t, batch, paired, decisions
from .capture import observation_digest

SEEDS={'example':[42],'discovery':list(range(5200,5216)),'holdout':list(range(6200,6216))}
WORLDS=3
FIGHTS=3
LIMIT=350
SOURCE=Path(__file__)
OUTPUT=SOURCE.with_name('draft_study.json')


def first_reward(seed):
    ep=t.runtime()[0].episode(t.CONFIG,seed)
    prefix=[]
    for _ in range(150):
        obs=ep.observation()
        kind=t._kind(obs)
        preferred,options=t._policy(ep,obs,kind)
        if kind=='card_reward':
            commands=dict(ep.engine_actions())
            skip=next((o['action'] for o in options if commands[o['action']]=='skip'),None)
            if skip is None or not commands[preferred].startswith('pick choice '):
                return
            d=decisions.explain(ep,dict(chosen=preferred,options=options,kind=kind))
            card=d['evidence']['action']['card']
            if card['same_deck_count']:
                return
            return ep,dict(seed=seed,observation=observation_digest(obs),prefix=prefix,
                           options=options,a=preferred,b=skip,card=card,start=paired.resources(obs))
        prefix.append(preferred)
        if ep.step(preferred):
            return


def simulate(ep,action,card):
    from sts_bridge.shadow import network_mask
    policy=t.runtime()[0].net
    result=dict(actions=[],combats=[],route=[],play=[],estimate=None,stop='limit')
    fight=None
    last=None
    for i in range(LIMIT+1):
        obs=ep.observation()
        state=paired.resources(obs)
        current=state['floor']
        if current!=last:
            result['route'].append(dict(floor=current,hp=state['hp'],gold=state['gold'],deck=state['deck_size']))
            last=current
        if fight is not None and (not state['turn'] or current!=fight['floor']):
            fight['end']=state
            fight=None
            if len(result['combats'])==FIGHTS:
                result['stop']='three_combats'
                break
        if state['turn'] and fight is None:
            public=decisions.PublicState(obs,ep.deck())
            fight=dict(floor=current,start=state,enemies=[m['id'] for m in public.monsters.values()],end=None)
            result['combats'].append(fight)
        if i==LIMIT:
            break
        mask=network_mask(ep,obs['mask'][0])
        if result['estimate'] is None and policy.map_screen(obs,mask):
            result['estimate']=t._estimate(obs,mask,'map')
            result['estimate']['floor']=current
        move=action if not i else int(policy.greedy(obs,mask))
        if state['kind']=='combat_turn':
            label=t._label(move,dict(ep.engine_actions())[move],obs,'combat_turn')
            if label.split(' → ')[0].rstrip('+')==card:
                result['play'].append(dict(step=i,floor=current,turn=state['turn'],label=label))
        result['actions'].append(move)
        if ep.step(move):
            terminal,cut,won=t._finish(ep,1)
            result.update(stop=cut or terminal,won=won)
            break
    return result


def run(seed):
    found=first_reward(seed)
    if not found:
        return dict(seed=seed,excluded=True)
    ep,row=found
    from sts_bridge.winif import world_seeds
    row['pairs']=[]
    for w in world_seeds(30271,seed,WORLDS):
        world=ep.copy()
        world.determinize(w)
        if observation_digest(world.observation())!=row['observation']:
            raise ValueError('Visible state changed')
        pair=dict(world=str(w))
        for key in 'ab':
            pair[key]=simulate(world.copy(),row[key],row['card']['id'])
        row['pairs'].append(pair)
    return row


def route_check(row,ep):
    """Reconstruct locations and resource exchanges without rerunning the policy."""
    for pair in row['pairs']:
        world=ep.copy()
        world.determinize(int(pair['world']))
        if observation_digest(world.observation())!=row['observation']:
            raise ValueError('Invalid study snapshot')
        for k in 'ab':
            branch=world.copy()
            data=pair[k]
            frames={r['floor']:r for r in data['route']}
            if data['actions'][0]!=row[k]:
                raise ValueError('Unexpected first action')
            for action in data['actions']:
                obs=branch.observation()
                s=t._scalars(obs,('floor','act','room_kind'))
                entry=frames[s['floor']]
                if 'node' not in entry:
                    entry.update(act=s['act'],room=s['room_kind'],
                                 node=[i for i,r in enumerate(obs['map'][0]) if int(r[2])&2])
                branch.step(action)
            if data['stop']=='three_combats':
                if paired.resources(branch.observation())!=data['combats'][-1]['end']:
                    raise ValueError('Different end of third combat')
            elif data['stop']=='DEATH' and branch.terminal!='DEATH':
                raise ValueError('Death did not reproduce')


def differences(pair):
    a,b=pair['a'],pair['b']
    result=[]
    for x,y in zip(a['combats'],b['combats']):
        if not x['end'] or not y['end'] or (x['floor'],x['enemies'])!=(y['floor'],y['enemies']):
            break
        def prefix(branch):
            return [(s['act'],s['floor'],s['node'],s['room']) for s in branch['route'] if s['floor']<=x['floor']]
        if prefix(a)!=prefix(b) or any(len(item[2])!=1 for item in prefix(a)):
            break
        result.append(x['end']['hp']-y['end']['hp'])
    return result


def summary(cases):
    included=[r for r in cases if 'pairs' in r]
    pairs=[p for r in included for p in r['pairs']]
    d=[differences(p) for p in pairs]
    stats=[]
    for i in range(FIGHTS):
        values=[x[i] for x in d if len(x)>i]
        stats.append(dict(matched=len(values),higher=sum(v>0 for v in values),equal=values.count(0),
                          lower=sum(v<0 for v in values)))
    return dict(screened=len(cases),eligible=len(included),pairs=len(pairs),stages=stats,
                reversal=sum(len(x)==3 and x[0]*x[2]<0 for x in d),
                deaths={k:sum(p[k]['stop']=='DEATH' for p in pairs) for k in 'ab'},
                cuts={k:sum(p[k]['stop'] not in ('DEATH','VICTORY','three_combats') for p in pairs) for k in 'ab'})


def main(reuse=False):
    runtime=t.runtime()[0].versions
    signature=batch.digest(SOURCE.read_bytes().replace(b'\r\n',b'\n')+batch.encode(runtime)+
                           batch.signature('paired',{}).encode()+batch.signature('decisions',{}).encode())
    folder=batch.CACHE/'draft'/signature
    if reuse:
        previous=json.loads(OUTPUT.read_bytes())
        if previous['runtime']!=runtime or previous['seeds']!=SEEDS:
            raise ValueError('Incompatible raw observations')
        prior=(batch.CACHE/'draft'/previous.get('raw_signature',previous['signature'])).resolve()
        if prior.parent!=(batch.CACHE/'draft').resolve() or not prior.is_dir():
            raise ValueError('Original checkpoints not found')
        folder=prior
    seeds=sum(SEEDS.values(),[])
    missing=[i for i in seeds if not (folder/f'{i}.json').exists()]
    with ProcessPoolExecutor(max_workers=4) as pool:
        for row in pool.map(run,missing):
            batch.atomic(folder/f"{row['seed']}.json",batch.encode(row))
            print(row['seed'],row.get('card',{}).get('id'),flush=True)
    cases=[json.loads((folder/f'{i}.json').read_bytes()) for i in seeds]
    for row in cases:
        if 'pairs' in row:
            route_check(row,first_reward(row['seed'])[0])
    results={k:summary([r for r in cases if r['seed'] in group]) for k,group in SEEDS.items()}
    print(results)
    batch.atomic(OUTPUT,batch.encode(dict(seeds=SEEDS,results=results,cases=cases,signature=signature,
                                         raw_signature=folder.name,runtime=runtime)))


if __name__=='__main__':
    main()
