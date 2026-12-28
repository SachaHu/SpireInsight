"""Fixed-seed holdout of combat choices whose short resource totals tie."""
from collections import Counter
import json

from . import batch, decisions, paired, timeline as t
from .capture import observation_digest

OUT = batch.HERE / 'even_hold.json'
SEEDS = range(8640, 8646)
SCAN_LIMIT = 130
WORLD_SALT = 20261229
FIELDS = ('hp', 'max_hp', 'potions', 'gold', 'deck_size', 'enemy_hp')
MECHANICS = ('hand', 'powers', 'energy', 'legal')
LONG_LIMIT = t.SHORT_STEPS


def snapshot(ep):
    obs = ep.observation()
    state = decisions.PublicState(obs, ep.deck())
    hand = []
    for i, row in enumerate(obs['cards'][0]):
        if not row[0]:
            continue
        card = state.card(i)
        if card['loc'] == 'HAND':
            hand.append([card['name'], card['cost_for_turn'], card['free'], card['count']])
    _, actions, inputs = t._actions(ep, obs)
    resources = paired.resources(obs)
    resources['enemy_hp'] = sum(max(0, m['hp']) for m in state.monsters.values())
    return dict(
        resources=resources, observation=observation_digest(obs), hand=sorted(hand),
        powers=[[slot, name, amount] for (slot, name), amount in sorted(state.powers.items())],
        energy=state.stats['energy'], legal=sorted({t._label(a, inputs[a], obs, state.kind) for a in actions}),
        enemies=[m['id'] for m in state.monsters.values()], monsters=list(state.monsters.values()),
        potions=state.potions, act=t._scalars(obs, ('act',))['act'],
    )


def short_branch(world, action, before, cache):
    short = paired.branch(world.copy(), action, before, cache)
    if short['stop'] != 'next_turn':
        return short, None, None
    ep = world.copy()
    labels = []
    for move in short['actions']:
        obs = ep.observation()
        labels.append(t._label(move, dict(ep.engine_actions())[move], obs, t._kind(obs)))
        if ep.step(move):
            raise ValueError('Short prefix terminated during replay')
    if paired.resources(ep.observation()) != short['end']:
        raise ValueError('Short prefix endpoint changed during replay')
    short['labels'] = labels
    return short, snapshot(ep), ep


def eligibility(a, b):
    if a is None or b is None:
        return 'not_next_turn'
    ra, rb = a['resources'], b['resources']
    if a['enemies'] != b['enemies'] or any(ra[k] != rb[k] for k in ('floor', 'turn', 'kind')):
        return 'unmatched_short_boundary'
    if any(ra[k] != rb[k] for k in FIELDS):
        return 'short_resources_differ'
    if not any(a[k] != b[k] for k in MECHANICS):
        return 'no_selected_mechanism_difference'
    return 'selected'


def continuation(ep, fork, prefix):
    if observation_digest(ep.observation()) != fork['observation']:
        raise ValueError('Long rollout starts at a different short endpoint')
    actions = []
    labels = []
    last_turn = fork['resources']['turn']
    while not ep.done:
        obs = ep.observation()
        resources = paired.resources(obs)
        if resources['floor'] != fork['resources']['floor']:
            return dict(stop='different_floor', end=snapshot(ep), actions=actions, labels=labels, last_turn=last_turn)
        if not resources['turn']:
            return dict(stop='combat_end', end=snapshot(ep), actions=actions, labels=labels, last_turn=last_turn)
        if len(actions) + len(prefix) >= LONG_LIMIT:
            return dict(stop='step_limit', end=None, actions=actions, labels=labels, last_turn=last_turn)
        last_turn = resources['turn']
        mask, _, inputs = t._actions(ep, obs)
        move = int(t.runtime()[0].net.greedy(obs, mask))
        actions.append(move)
        labels.append(t._label(move, inputs[move], obs, resources['kind']))
        ep.step(move)
    outcome, cut, won = t._finish(ep, fork['act'])
    return dict(stop=cut or 'terminal', terminal=outcome, won=won, end=None,
                actions=actions, labels=labels, last_turn=last_turn)


def action_followup(label, short, long):
    """Track visible labels. Repetition can come from another copy of a card."""
    if label in short['labels'][1:]:
        return 'same_label_this_turn'
    if label in long['labels']:
        return 'same_label_later_turn'
    if short['labels'][0] == '结束回合':
        return 'ended_turn_instead'
    return 'label_not_seen_again'


def comparison(a, b):
    if a['stop'] == b['stop'] == 'combat_end':
        ra, rb = a['end']['resources'], b['end']['resources']
        if all(ra[k] == rb[k] for k in ('floor', 'turn', 'kind')):
            return dict(status='matched_combat_end', delta={k: ra[k] - rb[k] for k in FIELDS[:5]})
    return dict(status='terminal_or_unmatched', stops=[a['stop'], b['stop']])


def run(seed):
    runtime = t.runtime()[0]
    from sts_bridge.winif import world_seeds

    ep = runtime.episode(t.CONFIG, seed)
    prefix = []
    rejected = Counter()
    cache = {}
    for index in range(SCAN_LIMIT):
        obs = ep.observation()
        mask, actions, _ = t._actions(ep, obs)
        chosen = int(runtime.net.greedy(obs, mask))
        if t._kind(obs) == 'combat_turn' and len(actions) > 1 and not t._reason(obs):
            preferred, options = t._policy(ep, obs, 'combat_turn')
            if preferred != chosen:
                raise ValueError('Policy mismatch')
            other = paired.alternative(dict(chosen=chosen, preferred=preferred, options=options))
            labels = {option['action']: option['label'] for option in options}
            if labels[chosen] == labels[other]:
                rejected['duplicate_label'] += 1
            else:
                before = t._scalars(obs, ('turn', 'floor', 'act'))
                root = observation_digest(obs)
                pairs = []
                for world_seed in world_seeds(WORLD_SALT, seed * SCAN_LIMIT + index, 2):
                    world = ep.copy()
                    world.determinize(world_seed)
                    if observation_digest(world.observation()) != root:
                        raise ValueError('Determinized root differs from recorded root')
                    a, sa, ea = short_branch(world, chosen, before, cache)
                    b, sb, eb = short_branch(world, other, before, cache)
                    status = eligibility(sa, sb)
                    if status != 'selected':
                        rejected[status] += 1
                        break
                    pairs.append((world_seed, a, sa, ea, b, sb, eb))
                if len(pairs) == 2:
                    evidence = []
                    for w, a, sa, ea, b, sb, eb in pairs:
                        la = continuation(ea, sa, a['actions'])
                        lb = continuation(eb, sb, b['actions'])
                        evidence.append(dict(
                            seed=str(w), differences=[k for k in MECHANICS if sa[k] != sb[k]],
                            a=dict(short=a, fork=sa, long=la), b=dict(short=b, fork=sb, long=lb),
                            comparison=comparison(la, lb),
                            a_label_in_b=action_followup(labels[chosen], b, lb),
                            b_label_in_a=action_followup(labels[other], a, la),
                        ))
                    return dict(seed=seed, status='selected', index=index, prefix=prefix, root=snapshot(ep),
                                a=chosen, b=other, labels=[labels[chosen], labels[other]],
                                rejected=dict(rejected), pairs=evidence)
        prefix.append(chosen)
        if ep.step(chosen):
            break
    return dict(seed=seed, status='excluded', prefix=prefix, rejected=dict(rejected),
                stop='engine_done' if ep.done else 'scan_limit')


def collect():
    runtime = t.runtime()[0].versions
    files = ('even_hold.py', 'paired.py', 'decisions.py', 'timeline.py', 'capture.py')
    version = batch.digest(batch.encode(runtime) + b''.join(
        (batch.HERE / name).read_bytes().replace(b'\r\n', b'\n') for name in files))
    cache = batch.CACHE / 'even-hold' / version
    rows = []
    for seed in SEEDS:
        path = cache / f'{seed}.json'
        if not path.exists():
            batch.atomic(path, batch.encode(run(seed)))
        row = json.loads(path.read_bytes())
        if row['seed'] != seed:
            raise ValueError('Seed mismatch in checkpoint')
        rows.append(row)
        print(seed, row['status'], row.get('index'), row.get('labels'), flush=True)
    batch.atomic(OUT, batch.encode(dict(runtime=runtime, signature=version, rows=rows,
                                        scan_limit=SCAN_LIMIT, long_limit=LONG_LIMIT, world_salt=WORLD_SALT)))


def summary(runtime):
    """Expose the precomputed evidence only for the engine and policy that generated it."""
    data = json.loads(OUT.read_bytes())
    if runtime != data['runtime']:
        return dict(text='当前引擎或策略版本与留出实验不同，留出证据暂不可用。', evidence={})
    rows = data['rows']
    pairs = [pair for row in rows for pair in row.get('pairs', ())]
    matched = [pair['comparison']['delta'] for pair in pairs
               if pair['comparison']['status'] == 'matched_combat_end']
    hp_ties = sum(delta['hp'] == 0 for delta in matched)
    text = (
        f'固定留出 {len(rows)} 局，按局内顺序取首个两次配对均短期资源持平但可见机制分化的节点。'
        f'{len(pairs)} 对中 {len(matched)} 对在同场战后可比，{hp_ties} 对战后生命持平。'
        '大颚虫例中先防御相对先打击为 0／−2 生命，两个世界里均在本回合补打同名打击。'
        '中酸液史莱姆例中先防御为 +3／+3，先打击的一侧到下回合才再出同名防御。'
        '先核对两边是否仍能在受击或洗牌前补上动作，再检查下回合手牌能否延续计划。'
        '记录按动作显示名称追踪，同名牌可能来自另一张副本。数值限于这些种子和后续策略的同场战后，'
        '战后生命相同的分支仍可经过不同出牌路径。'
    )
    return dict(text=text, evidence=data)


if __name__ == '__main__':
    collect()
