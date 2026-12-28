"""Separate the two potions in case 2008, then test the same belt on fresh seeds."""
import json
from . import study as s
from .lab import HERE, read

SEEDS = [2008, *range(3001,3007)]
BELT = ['PowerPotion','FairyPotion']


def measure(seed, reverse=False):
    e, prefix, _, reason = s.locate_campfire(seed)
    if e is None:
        return dict(seed=seed, excluded=reason, prefix=prefix)
    obs = e.observation()
    act, floor, hp, maximum = s.read_scalars(obs, 'act','floor','hp','max_hp')
    root = s.obs_digest(obs)
    full = e.copy()
    belt = BELT[::-1] if reverse else BELT
    if seed != 2008 or reverse:
        full.clear_potions()
        for name in belt:
            if not full.obtain_potion(name):
                raise ValueError('cannot set belt')
    result = {}
    for label, removed in [('both',[]),('fairy',[0]),('power',[1]),('empty',[0,1])]:
        t = full.copy()
        for slot in removed:
            slot = 1-slot if reverse else slot
            if t.remove_potion(slot) != belt[slot]:
                raise ValueError('wrong slot')
        rows = []
        for h in range(1,maximum+1):
            t.set_hp(h)
            rows.append(s.point(t))
        result[label] = s.describe_sweep(rows)
    if s.obs_digest(e.observation()) != root:
        raise ValueError('root changed')
    return dict(seed=seed,prefix=prefix,digest=root,act=act,floor=floor,hp=hp,max_hp=maximum,
                original_potions=s.read_potions(obs),variants=result)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--reverse-only', action='store_true')
    args = parser.parse_args()
    s.load_runtime()
    from sts_env import vocab_names
    names = vocab_names()
    original = read(HERE/'study.json')
    metadata = {}
    for cohort in original['cohorts'].values():
        for c in cohort['cases']:
            obs = s.replay_case(c).observation()
            metadata[c['id']] = dict(
                potions=[names['potion'][i-1] for i in c['potions']],
                options={str(a):names['campfire_option'][int(obs['options'][0,a-207,1])-1]
                         for a in c['legal_actions']})
    path = HERE/'factor.json'
    cases = read(path)['cases'] if args.reverse_only else [measure(seed) for seed in SEEDS]
    for c in cases:
        reverse = measure(c['seed'], True)
        if c.get('digest') != reverse.get('digest'):
            raise ValueError('replayed decision differs')
        c['swapped'] = reverse.get('variants', {})
        print(c['seed'],{k:v['transitions'] for k,v in c.get('variants',{}).items()},flush=True)
    out = dict(model=s.POLICY_SHA256,engine='1.8.1',config=s.CONFIG,belt=BELT,
               discovery=[2008],holdout=SEEDS[1:],cases=cases,metadata=metadata)
    path.write_text(json.dumps(out,separators=(',',':')),encoding='utf8')


if __name__ == '__main__':
    main()
