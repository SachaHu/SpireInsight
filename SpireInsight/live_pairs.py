"""Bounded, same-world first-action comparisons on Steam's own engine."""
from collections import Counter
from time import perf_counter

from . import capture, live_combat, steam_branches

WORLDS = 2
LIMIT = 16
BUDGET = .38
SUPPORTED = {'COMBAT_TURN', 'CARD_REWARD', 'COMBAT_REWARD', 'CAMPFIRE', 'SHOP', 'EVENT', 'NEOW'}


def _label(move, gs, kind, eng):
    from sts_bridge import advisor
    text = advisor.describe(move, kind, gs, eng)
    if move.startswith('play '):
        _, src, target = move.split()
        combat = gs['combat_state']
        text = combat['hand'][int(src)]['name']
        if target != 'tn' and sum(not m.get('is_gone') for m in combat['monsters']) > 1:
            text += '→' + str(int(target[1:])+1) + '号'
    return text


def _actions(net, sh, gs, rec, cands, eng):
    """Rank the full action mask, including alternatives below the HUD cutoff."""
    from sts_bridge.advisor import probabilities
    obs, mask = sh.observation(), sh.mask()
    p = probabilities(net.logits(obs,mask),mask)
    top = rec['top']
    legal = dict(sh.env.engine_actions())
    options = []
    for a, move in sorted(cands, key=lambda x:(x[0]!=top,-p[x[0]],x[0])):
        if not mask[a] or legal.get(a)!=move:
            return []
        name = _label(move,gs,rec['kind'],eng)
        if any(o['name']==name for o in options):
            continue
        options.append(dict(action=int(a),name=name,move=move,p=round(float(p[a]),5)))
    if not options or options[0]['action']!=top:
        return []
    return options


def _value(obs, key):
    return int(obs['scalars'][0,steam_branches.schema().col('scalars',key)])


def _frame(obs):
    foes = [m for m in obs['monsters'][0] if m[0] and m[3]>0]
    return dict(act=_value(obs,'act'),floor=_value(obs,'floor'),turn=_value(obs,'turn'),
                room=_value(obs,'room_kind'),kind=int(obs['scalars'][0,0]),hp=_value(obs,'hp'),gold=_value(obs,'gold'),
                max_hp=_value(obs,'max_hp'),deck=_value(obs,'deck_size'),
                potions=sum(bool(v[1]) for v in obs['potions'][0] if v[0]),
                enemy=sum(int(m[3]) for m in foes),foes=[(int(m[0]),int(m[2])) for m in foes])


TRACE_LIMIT = 6
TRACE_COLUMNS = ('card', 'target', 'energy_after', 'block_after', 'hp_after', 'visible_enemy_hp_after')


def _trace_hand(obs):
    hand_loc = steam_branches.schema().enums['loc'].index('HAND')
    return [(int(c[0]), int(c[4])) for c in obs['cards'][0] if c[0] and c[1] == hand_loc]


def _trace_foes(obs):
    return {int(m[2]): ((int(m[0]), int(m[1])), int(m[3])) for m in obs['monsters'][0] if m[0]}


def _branch(ep, action, net, cache, deadline, hand, stale, *, trace_names=None):
    """Stop at the next turn or combat exit. Outside combat follow into turn two."""
    actions, path, plays = [], [], []
    visible = {key:list(names) for key,names in hand.items()}
    initial = None
    turn = None
    trace = []
    trace_open = trace_names is not None
    playable = None
    remaining = []
    foes = {}
    original_slots = {}
    for _ in range(LIMIT):
        if stale() or perf_counter() >= deadline:
            raise TimeoutError
        obs = ep.observation()
        frame = _frame(obs)
        if not path or path[-1][:2] != (frame['act'],frame['floor']):
            node = tuple(i for i,r in enumerate(obs['map'][0]) if int(r[2])&2)
            path.append((frame['act'],frame['floor'],_value(obs,'room_kind'),node))
        if frame['turn'] and turn is None:
            turn = frame['turn']
            initial = [(int(m[0]),int(m[2]),int(m[3])) for m in obs['monsters'][0] if m[0]]
        if actions:
            key = capture.observation_digest(obs)
            if key not in cache:
                cache[key] = int(net.greedy(obs,obs['mask'][0]))
            action = cache[key]
        if not obs['mask'][0,action]:
            raise ValueError('branch action unavailable')
        if (hand and plays is not None) or trace_open:
            move = dict(ep.engine_actions()).get(action,'').split()
        if hand and plays is not None:
            if move and move[0]=='play':
                card = obs['cards'][0,int(move[1])]
                code = int(card[0]),int(card[4])
                if visible.get(code):
                    plays.append(visible[code].pop())
                else:
                    plays = None  # do not present a simulated future draw as a known card
            elif move!=['end']:
                plays = None
        step = None
        if trace_open:
            if not actions:
                remaining = list(zip(_trace_hand(obs), trace_names, strict=True))
                foes = _trace_foes(obs)
                original_slots = {identity: slot + 1 for slot, (identity, _) in foes.items()}
            if move != ['end']:
                if len(trace) == TRACE_LIMIT or not move or move[0] != 'play':
                    trace_open = False
                else:
                    pos = int(move[1])
                    target = None if move[2] == 'tn' else int(move[2][1:])
                    identity, hp = foes.get(target, (None, 0))
                    if (pos >= len(remaining) or (target is not None and
                            (hp <= 0 or identity not in original_slots))):
                        trace_open = False
                    else:
                        _, name = remaining.pop(pos)
                        step = [name, original_slots.get(identity)]
        actions.append(action)
        if ep.step(action):
            return dict(stop='terminal',actions=actions)
        after = ep.observation()
        end = _frame(after)
        reached_end = turn is not None and (end['turn']!=turn or end['floor']!=frame['floor'])
        if step is not None:
            if reached_end:
                # Transitions can reset combat fields. Resources are reported separately.
                trace.append(step + [None, None, None, None])
            else:
                foes = _trace_foes(after)
                trace.append(step + [_value(after, 'energy'), _value(after, 'block'), end['hp'],
                                    {str(original_slots[identity]): hp for identity, hp in foes.values()
                                     if identity in original_slots}])
                # Stop when added, removed or reordered cards make provenance ambiguous.
                trace_open = _trace_hand(after) == [code for code, _ in remaining]
                if trace_open and len(actions)==1:
                    # Only verified original hand slots. Count neither targets nor copies twice.
                    mask = after['mask'][0]
                    playable = sorted({remaining[pos][1] for aid,command in ep.engine_actions()
                                       if command.startswith('play ') and 0<=aid<len(mask) and mask[aid]
                                       and 0<=(pos:=int(command.split()[1]))<len(remaining)})
        if reached_end:
            stop = 'next_turn' if end['turn']==turn+1 else 'combat_end' if not end['turn'] else 'other'
            result = dict(stop=stop,actions=actions,path=path,initial=initial,end=end,plays=plays)
            if trace_names is not None:
                result['trace'] = dict(steps=trace, complete=trace_open)
                if playable is not None:
                    result['trace']['playable_after_opening'] = playable
                if stop == 'next_turn':
                    # Keep only public original identities. Do not export new enemies or cards.
                    result['trace']['next_turn'] = dict(
                        block=_value(after,'block'),
                        surviving_original_hp={str(original_slots[k]): h
                            for k,h in _trace_foes(after).values() if h>0 and k in original_slots})
            return result
    return dict(stop='limit',actions=actions)


def _match(a,b,combat):
    if a['stop']!=b['stop'] or a['stop'] not in ('next_turn','combat_end'):
        return '中止或终点不同'
    if a['path']!=b['path'] or (not combat and any(len(p[3])!=1 for p in a['path'])):
        return '路径不同或不明'
    if not a['initial'] or a['initial']!=b['initial']:
        return '初始敌阵不一致'
    if any(a['end'][k]!=b['end'][k] for k in ('act','floor','turn','kind','room')):
        return '终点未对齐'
    if any((v['end']['act'],v['end']['floor'])!=v['path'][-1][:2] for v in (a,b)):
        return '跨层'
    return None


def _block_probe(net,sh,gs,options,cands,eng):
    """Change one visible input, never the game or the simulator's action mask."""
    combat = gs['combat_state']
    threat = live_combat._threat(gs,combat.get('monsters') or [])
    if threat is None:
        return None
    obs = sh.observation()
    block = _value(obs,'block')
    target = threat if threat>block else 0
    if target==block or block!=combat['player']['block'] or not 0<=target<=999:
        return None
    probe = dict(obs,scalars=obs['scalars'].copy())
    probe['scalars'][0,steam_branches.schema().col('scalars','block')] = target
    if _value(probe,'block')!=target:
        return None
    top = int(net.greedy(probe,sh.mask()))
    if top not in dict(cands):
        return None
    name = _label(dict(cands)[top],gs,'COMBAT_TURN',eng)
    return f"若模型看到格挡为{target}，" + ('首选不变' if name==options[0]['name'] else '改选'+name[:8])


def _span(values):
    low,high = min(values),max(values)
    return str(low) if low==high else f'{low}至{high}'


def _finish_rows(pairs,names,probe):
    # Winning this turn vs still fighting is itself a result, never an HP gap.
    if len(pairs)!=WORLDS:
        return []
    for winner,other,i in [('a','b',0),('b','a',1)]:
        if all(p[winner]['stop']=='combat_end' and p[other]['stop']=='next_turn'
               and p[winner]['end']['kind']==steam_branches.schema().enums['decision_kind'].index('COMBAT_REWARD')
               and p[winner]['path']==p[other]['path'] and p[winner]['initial']==p[other]['initial']
               and all((p[k]['end']['act'],p[k]['end']['floor'])==p[k]['path'][0][:2] for k in ('a','b'))
               for p in pairs):
            rows=[('依据',f"两次模拟先{names[i][:7]}都当回合打赢"),
                  ('取舍',f"先{names[1-i][:7]}则都进入下回合" ),
                  ('对比','战后与下回合不直接比血量')]
            if probe:
                rows.append(('试算',probe))
            return rows
    return []


def _same_plan(good):
    plans=[p[side].get('plays') for p in good for side in ('a','b')]
    if not all(plans) or any(Counter(v)!=Counter(plans[0]) for v in plans):
        return None
    counts=Counter(plans[0])
    if len(counts)<2:
        return None
    text='、'.join(f'{n}张{card}' for card,n in counts.items())
    return '都打出'+text if len(text)<=16 else '两边打出的牌相同，顺序不同'


def _lines_of_play(good):
    lines = []
    for side in ('a','b'):
        plays = good[0][side].get('plays')
        if not plays or any(p[side].get('plays')!=plays for p in good):
            return None
        lines.append('→'.join(plays))
    text = ' / '.join(lines)
    return text if len(text)<=22 and lines[0]!=lines[1] else None


def summarize(pairs, names, combat, probe):
    """Report outcomes, including inconvenient signs. Never turn a tie into support."""
    good = [p for p in pairs if not p['reason']]
    if len(good)!=WORLDS or len(pairs)!=WORLDS:
        return _finish_rows(pairs,names,probe) if combat else []
    if len({p['a']['stop'] for p in good})!=1:
        return []
    end = '下回合' if good[0]['a']['stop']=='next_turn' else '战后'
    if not combat and end=='下回合':
        end='首战第2回合'
    both = [(p['a']['end'],p['b']['end']) for p in good]
    hp = [a['hp']-b['hp'] for a,b in both]
    enemy = [b['enemy']-a['enemy'] for a,b in both]
    aligned = all(a['foes']==b['foes'] for a,b in both)
    def change(nums,more,less):
        if min(nums)<0<max(nums):
            return '方向不一'
        return (more if max(nums)>0 else less)+_span([abs(x) for x in nums])
    facts = []
    if any(hp):
        facts.append(change(hp,'多留','少留')+'血' if not min(hp)<0<max(hp) else '血差反向')
    if not aligned:
        counts=[len(a['foes'])-len(b['foes']) for a,b in both]
        facts.append(change(counts,'敌多','敌少')+'个' if any(counts) and min(counts)*max(counts)>=0 else '敌阵不同')
    elif any(enemy):
        facts.append(change(enemy,'敌少','敌多')+'血' if not min(enemy)<0<max(enemy) else '敌血差反向')
    for key,name in [('potions','药'),('max_hp','血上限'),('gold','金'),('deck','张牌')]:
        diff = [a[key]-b[key] for a,b in both]
        if any(diff):
            facts.append(change(diff,'多','少')+name)
    if not facts:
        facts.append('我方与敌方血量都持平')
    elif not any(hp):
        facts.insert(0,'我方同血')
    a,b = names
    summary = '，'.join(facts[:2])
    if len(summary)+len(end)>21:
        summary = facts[0]+'，另有差异'
    plan = _same_plan(good) if combat else None
    sequence = _lines_of_play(good) if combat else None
    if not any(hp) and aligned and max(enemy)<0:
        summary = '我方同血，备选让敌少'+_span([-x for x in enemy])+'血'
    rows = [('依据',f'{len(good)}次模拟，先{a[:7]}比先{b[:7]}'),
            ('取舍',end+'，'+summary),
            ('对比',sequence or plan or f"可比{len(good)}/{WORLDS}对 · "+('另有资源差' if len(facts)>2 else '同策略续走'))]
    if plan and len(plan)<=13 and len(facts)==1 and not any(hp) and not any(enemy) and aligned:
        rows[1] = ('取舍',end+'血量持平，'+plan)
        rows[2] = ('对比','出牌顺序不同，未见血量优势')
        if probe and '改选' in probe:
            rows[0] = ('依据',f'两次模拟，两种起手到{end}血量持平')
            rows[2] = ('对比',sequence or plan)
            rows[1] = ('取舍',probe)
            probe = '只改模型输入，固定可选动作'
    if probe:
        rows.append(('试算',probe))
    return rows


def evaluate(net,sh,gs,rec,cands,eng,stale):
    if (not rec or rec['kind'] not in SUPPORTED or len(cands)<2 or not rec.get('options')
            or gs.get('class')!='IRONCLAD' or (gs.get('selfsts') or {}).get('language')!='ZHS'):
        return None
    from sts_bridge.winif import world_seeds
    from sts_env import _native
    from types import SimpleNamespace
    from .journal import visible_state
    deadline = perf_counter()+BUDGET
    combat = rec['kind']=='COMBAT_TURN'
    if combat and any(r.get('id')=='Runic Dome' for r in gs.get('relics') or []):
        return None
    obs = sh.observation()
    if list(map(int,obs['scalars'][0,2:6]))!=[gs['act'],gs['floor'],gs['current_hp'],gs['max_hp']]:
        return None
    steam_branches.compare_wire(sh.env,SimpleNamespace(native=_native),visible_state({'game_state':gs}))
    options = _actions(net,sh,gs,rec,cands,eng)
    if len(options)<2:
        return None
    a,b = options[:2]
    if a['name'][:7]==b['name'][:7]:
        return None
    digest = capture.observation_digest(obs)
    cache, pairs = {}, []
    hand = {}
    if combat:
        for pos,card in enumerate(gs['combat_state']['hand']):
            code = int(obs['cards'][0,pos,0]),int(obs['cards'][0,pos,4])
            hand.setdefault(code,[]).append(card['name'])
    for seed in world_seeds(231571,rec['decision'],WORLDS):
        world = sh.env.copy()
        world.determinize(seed)
        if capture.live_observation_digest(world)!=digest:
            return None
        try:
            left,right = [_branch(world.copy(),o['action'],net,cache,deadline,hand,stale) for o in (a,b)]
        except TimeoutError:
            break
        pairs.append(dict(world=str(seed),a=left,b=right,reason=_match(left,right,combat)))
    probe = dict(rec.get('explanation',[])).get('试算') if not combat else None
    if combat and len(pairs)==WORLDS and not stale() and not rec.get('free_kill') and perf_counter()<deadline:
        probe = _block_probe(net,sh,gs,options,cands,eng)
    rows = summarize(pairs,[a['name'],b['name']],combat,probe)
    if not rows or perf_counter()>deadline:
        return None
    return dict(rows=rows,pairs=pairs,options=[a,b])
