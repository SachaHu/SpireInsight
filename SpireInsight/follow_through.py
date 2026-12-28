"""Extend predefined action pairs to combat end or actual terminal outcomes."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import json
from . import timeline as t, batch, decisions
from .capture import observation_digest

OUT=batch.HERE/'follow_through.json'
PAIRS={303:(208,207),347:(15,29),356:(29,0),363:(15,9)}
RECHECK=20261227


def simulate(spec):
    index,world=spec
    ep=t.replay(index)
    before=observation_digest(ep.observation())
    a,b=PAIRS[index]
    short=index!=303
    result=t._world(ep,world,a,b,short,t.SHORT_STEPS if short else t.MAX_STEPS)
    ep.determinize(world)
    if observation_digest(ep.observation())!=before:
        raise ValueError('Non-public root')
    for k in 'ab':
        branch=ep.copy()
        row=result[k]
        changes=[]
        prior=None
        for i,action in enumerate(row['actions']):
            obs=branch.observation()
            kind=t._kind(obs)
            label=t._label(action,dict(branch.engine_actions())[action],obs,kind)
            floor=t._scalars(obs,('floor',))['floor']
            if index==303:
                deck=branch.deck()
                measurement=(sum(c['id']=='Regret' for c in deck),t._scalars(obs,('gold',))['gold'])
                if measurement!=prior:
                    changes.append(dict(step=i,floor=floor,regret=measurement[0],gold=measurement[1]))
                    prior=measurement
            else:
                state=decisions.PublicState(obs,branch.deck())
                values={name:state.stats[name] for name in ('turn','hp','block','hand_size','exhaust_size','energy')}
                powers={name:v for (slot,name),v in state.powers.items() if slot==0}
                changes.append(dict(step=i,action=label,**values,powers=powers))
            branch.step(action)
        if row['end'] and row['end']!=t._scalars(branch.observation(),t.RESOURCES):
            raise ValueError('Reconstructed end differs')
        if row['terminal'] and row['terminal']!=branch.terminal:
            raise ValueError('Reconstructed terminal differs')
        row['evidence']=changes
    return result


def main():
    trace=t.timeline()
    runtime=t.runtime()[0]
    from sts_bridge.winif import world_seeds
    code=Path(__file__).read_bytes().replace(b'\r\n',b'\n')
    version=batch.digest(code+batch.signature('paired',trace).encode()+batch.encode(runtime.versions))
    cache=batch.CACHE/'long'/version
    cases={}
    pending={}
    with ProcessPoolExecutor(max_workers=4) as pool:
        for i,(a,b) in PAIRS.items():
            n=trace['nodes'][i]
            if a!=n['chosen'] or b not in {o['action'] for o in n['options']}:
                raise ValueError('Unexpected trajectory')
            keys=world_seeds(t.SAMPLING_SEED,i,3 if i==303 else 4)+world_seeds(RECHECK,i,3 if i==303 else 4)
            if len(set(keys))!=len(keys):
                raise ValueError('World overlap')
            cases[i]=dict(index=i,a=a,b=b,observation=n['observation'],worlds=list(map(str,keys)),pairs=[])
            for seed in keys:
                p=cache/f'{i}-{seed}.json'
                if not p.exists():
                    pending[p]=pool.submit(simulate,(i,seed))
        from concurrent.futures import as_completed
        by_job={v:k for k,v in pending.items()}
        for fut in as_completed(by_job):
            p=by_job[fut]
            batch.atomic(p,batch.encode(fut.result()))
            print('Saved',p.name,flush=True)
    for i,c in cases.items():
        for w in c['worlds']:
            result=json.loads((cache/f'{i}-{w}.json').read_bytes())
            if result['seed']!=w:
                raise ValueError('Wrong world')
            c['pairs'].append(result)
        print(i,[(p['a']['terminal'] or (p['a']['end'] or {}).get('hp'),p['b']['terminal'] or
                 (p['b']['end'] or {}).get('hp')) for p in c['pairs']])
    batch.atomic(OUT,batch.encode(dict(trace_sha256=batch.digest(batch.encode(trace)),runtime=runtime.versions,
                                       signature=version,rows=cases)))


if __name__=='__main__':
    main()
