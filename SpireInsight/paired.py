"""Short, paired counterfactuals at each branching decision, on fresh hidden worlds."""
from . import timeline as t
from .capture import observation_digest

WORLD_COUNT = 2
LIMIT = 16
FIELDS = ('floor', 'hp', 'max_hp', 'block', 'energy', 'turn', 'hand_size', 'gold', 'deck_size')


def resources(obs):
    out = t._scalars(obs, FIELDS)
    out['enemy_hp'] = sum(max(0,int(row[3])) for row in obs['monsters'][0] if row[0])
    out['potions'] = sum(bool(row[1]) for row in obs['potions'][0] if row[0])
    out['kind'] = t._kind(obs)
    return out


def alternative(node):
    """Prefer the most probable distinct visible label, with a duplicate fallback."""
    candidates = sorted(node['options'], key=lambda o: -o['probability'])
    current = next(o for o in candidates if o['action']==node['chosen'])
    others = [o for o in candidates if o['action']!=current['action']]
    if not others:
        return None
    if node['chosen'] != node['preferred']:
        return node['preferred']
    return next((o['action'] for o in others if o['label']!=current['label']), others[0]['action'])


def branch(ep, action, before, cache):
    actions = []
    first = None
    while True:
        actions.append(action)
        if ep.step(action):
            outcome, cut, won = t._finish(ep, before['act'])
            return dict(actions=actions, first=first, end=None, terminal=outcome, won=won,
                        stop=cut or 'terminal')
        obs = ep.observation()
        state = resources(obs)
        if first is None:
            first = state
        if before['turn']:
            if state['turn']==0 or state['floor']!=before['floor']:
                stop = 'combat_end'
            elif state['turn']!=before['turn']:
                stop = 'next_turn'
            else:
                stop = None
        else:
            stop = 'battle_start' if state['turn'] else 'map' if state['kind']=='map' else None
        if stop or len(actions)>=LIMIT:
            return dict(actions=actions, first=first, end=state, stop=stop or 'step_limit')
        mask, _, _ = t._actions(ep, obs)
        key = (observation_digest(obs),mask.tobytes())
        if key not in cache:
            cache[key] = int(t.runtime()[0].net.greedy(obs,mask))
        action = cache[key]


def run(ep, node, n=WORLD_COUNT, cache=None):
    from sts_bridge.winif import world_seeds
    other = alternative(node)
    if other is None or not node['branchable']:
        return dict(status=node['reason'] or 'no_alternative', pairs=[])
    cache = {} if cache is None else cache
    original = ep.observation()
    before = t._scalars(original, ('turn','floor','act'))
    digest = observation_digest(original)
    if digest != node['observation']:
        raise ValueError('mismatched pre-action observation')
    pairs = []
    for seed in world_seeds(t.SAMPLING_SEED,node['index'],n):
        sampled = ep.copy()
        sampled.determinize(seed)
        if observation_digest(sampled.observation()) != digest:
            raise ValueError('hidden resampling changed public information')
        a = branch(sampled.copy(),node['chosen'],before,cache)
        b = branch(sampled.copy(),other,before,cache)
        same = (a['stop']==b['stop'] and a['stop'] in ('next_turn','combat_end','battle_start','map')
                and all(a['end'][k]==b['end'][k] for k in ('floor','turn','kind')))
        pairs.append(dict(seed=str(seed),a=a,b=b,matched=same))
    return dict(status='sampled',a=node['chosen'],b=other,pairs=pairs,limit=LIMIT)
