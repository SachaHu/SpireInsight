"""Independent 43 HP trials, first map four floors later. No pooling."""
import json
from .route_trial import OUT, branch, t, observation_digest


def run():
    data=json.loads(OUT.with_name('transfer.json').read_bytes())
    runtime=t.runtime()[0]
    from sts_bridge.winif import world_seeds
    for r in data['holdout']:
        seed=r['seed']
        if seed not in (7251,7253):
            continue
        path=OUT.with_name(f'pilot_{seed}.json')
        ep=runtime.episode(t.CONFIG,seed)
        for move in r['prefix']:
            if ep.step(move):
                raise ValueError('Early termination')
        row=r['route']
        if observation_digest(ep.observation())!=row['observation']:
            raise ValueError('Prefix mismatch')
        ep.set_hp(43)
        target=row['scan']['state']['floor']+4
        source=observation_digest(ep.observation())
        for j,w in enumerate(world_seeds(8314,seed,3)):
            dest=path if not j else path.with_stem(f'pilot_{seed}_{j+1}')
            pair=dict(seed=seed,world=str(w),target=target,source=source,runtime=runtime.versions)
            if dest.exists():
                saved=json.loads(dest.read_bytes())
                if any(saved[k]!=v for k,v in pair.items()):
                    raise ValueError('Stale trial')
                continue
            world=ep.copy()
            world.determinize(w)
            if source!=observation_digest(world.observation()):
                raise ValueError('Visible change')
            for key,label in [('elite','精英'),('rest','篝火')]:
                move,=[int(k) for k,v in row['scan']['options'].items() if label in v]
                pair[key]=branch(world.copy(),move,target)
            tmp=dest.with_suffix('.tmp')
            tmp.write_text(json.dumps(pair,ensure_ascii=False,indent=1),encoding='utf8')
            tmp.replace(dest)
            print(seed,target,pair['elite']['stop'],pair['rest']['stop'])


if __name__=='__main__':
    run()
