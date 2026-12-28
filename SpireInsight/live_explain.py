"""Chinese Steam panel. Facts are public, probes run on a disposable local copy."""
import re
from . import live_combat
from .decisions import CARD_RULES, RELIC_RULES, POTION_RULES


def _short(text, limit=21):
    text = ' '.join(text.split())
    return text if len(text) <= limit else text[:limit-1] + '…'


def _route(gs, index):
    """Count map edges, never infer the contents of a question mark."""
    nodes = gs['screen_state']['next_nodes']
    rooms = {'M':'普通战', 'E':'精英', '?':'未知房间', '$':'商店', 'R':'营火', 'T':'宝箱'}
    graph = {(n['x'], n['y']):n for n in gs.get('map') or []}
    def key(n):
        return n['x'], n['y']
    node = nodes[index]
    reach = {key(node)}
    rest = None
    for distance in range(1, 16):
        reach = {key(c) for pos in reach for c in graph.get(pos, {}).get('children', [])}
        if not reach:
            break
        if any(graph.get(pos, {}).get('symbol') == 'R' for pos in reach):
            rest = distance
            break
    first = {'M':'战斗可补牌，也可能损失血量', 'E':'打精英争遗物，先看血量和药水',
             'R':'先休整或升级，再迎接后续战斗', '$':f"带 {gs.get('gold',0)} 金进店，可买牌或删牌",
             '?':'未知房间也可能触发战斗', 'T':'宝箱可补遗物，留意蓝钥匙'}.get(node['symbol'])
    if rest:
        return [first, f'从该点最快再走 {rest} 步到营火']
    children = graph.get(key(node), {}).get('children', [])
    names = sorted({rooms.get(graph.get(key(c), {}).get('symbol'), '') for c in children} - {''})
    return [first, '下一层可走' + '、'.join(names) if names else None]


def _reward(gs, move):
    deck = gs.get('deck') or []
    if move == 'skip':
        return [f'保留现有 {len(deck)} 张牌的抽牌密度', '放弃本次补牌，后面未必再遇到']
    if move.startswith('opt ') and gs['screen_state'].get('bowl_available'):
        return ['用这次选牌机会换取生命上限']
    if not re.fullmatch(r'pick choice \d+',move):
        return []
    card = gs['screen_state']['cards'][int(move.split()[2])]
    code = card['id']
    copies = sum(c['id'] == code for c in deck)
    trade = f'已有 {copies} 张同名牌，注意重复抽到' if copies else f'现有 {len(deck)} 张，拿牌会稀释原牌组'
    synergy = {
        'Sever Soul':('消耗手中非攻击牌，打出单体伤害','先用完需要的防御和能力牌'),
        'Feel No Pain':('每消耗一张牌就能获得格挡','需要持续消耗才能收回启动成本'),
        'Shockwave':('群体虚弱减伤，易伤放大后续攻击','先留出费用，避免没能量防守'),
        'Barricade':('让多余格挡留到下回合','先看能否在启动回合保住血量'),
        'Body Slam':('把当前格挡转成伤害','缺少稳定格挡时伤害也会偏低'),
    }
    if code in synergy:
        return list(synergy[code])
    return [CARD_RULES.get(code) or {'ATTACK':'补攻击，争取更早结束战斗',
            'SKILL':'增加技能选项，留意出牌费用','POWER':'换取持续效果，先付启动费用'}.get(card.get('type')), trade]


def outside(gs, rec):
    option = rec['options'][0]
    move, label = option['input'], option['label']
    kind = rec['kind']
    screen = gs.get('screen_state') or {}
    if move.startswith('discard_potion '):
        return ['腾出药水栏，代价是失去这瓶药']
    if move.startswith('potion '):
        return [POTION_RULES.get(gs['potions'][int(move.split()[1])]['id']) or '现在用药会减少后续储备']
    if kind == 'CAMPFIRE' and move.startswith('opt '):
        action = screen['rest_options'][int(move.split()[1])].upper()
        gap = gs['max_hp'] - gs['current_hp']
        note = f"当前 {gs['current_hp']}/{gs['max_hp']} 血，离满血差 {gap}"
        rest = ('优先补血，放弃这次升级机会' if 'smith' in [s.lower() for s in screen['rest_options']]
                else '休息能补的血量受生命上限约束')
        return [note, {'REST':rest, 'SMITH':'强化后续出牌，本次不靠休息补血',
                       'RECALL':'拿红钥匙，留出后续营火做强化', 'LIFT':'提升起始力量，后续攻击受益',
                       'DIG':'放弃休整，换一次随机遗物机会','TOKE':'移走弱牌，减少后面抽到它的机会'}.get(action)]
    if kind == 'CARD_REWARD':
        return _reward(gs, move)
    if kind == 'MAP' and move.startswith('opt ') and screen.get('next_nodes'):
        return _route(gs, int(move.split()[1]))
    if kind == 'SHOP':
        gold = gs['gold']
        if move == 'skip':
            return [f'保留 {gold} 金给后续商店或事件','离店后无法再买本店商品']
        match = re.search(r'\((\d+) 金币\)$', label)
        cost = int(match[1]) if match else screen.get('purge_cost') if label == '移除卡牌' else None
        if type(cost) is int and 0 <= cost <= gold:
            item = next((v for group in ('cards','potions','relics') for v in screen.get(group, [])
                         if v.get('price') == cost and v.get('name') == label.split(' (')[0]), {})
            code = item.get('id')
            return [f'花 {cost} 金，按标价还剩 {gold-cost} 金',
                    CARD_RULES.get(code) or RELIC_RULES.get(code) or POTION_RULES.get(code)
                    or ('删掉弱牌，提高关键牌抽取机会' if not match else None)]
    if kind in ('GRID_SELECT','DECK_SELECT') and move.startswith('pick '):
        if screen.get('for_purge'):
            return [f'移除{label}，让其他牌更快上手','删打击会减少前期直接伤害' if label.startswith('打击') else None]
        if screen.get('for_upgrade'):
            return [f'强化{label}，不增加牌组厚度','收益取决于后续抽到和打出的次数']
        if screen.get('for_transform'):
            return ['把这张牌换成随机牌，结果未知']
    if kind in ('NEOW','EVENT') and '移除' in label and '牌' in label:
        return ['删掉低效牌，减少抽牌位占用','先检查删牌后输出和防御是否够用']
    if kind == 'BOSS_RELIC' and move.startswith('opt '):
        relic = screen['relics'][int(move.split()[1])]
        return [RELIC_RULES.get(relic['id'])]
    if kind == 'COMBAT_REWARD' and move == 'confirm' and screen.get('rewards'):
        return ['离开会放弃剩余奖励，先核对清单']
    return []


def _comparison(rec):
    first = rec['options'][0]
    other = next((o for o in rec['options'][1:] if o['label'] != first['label']), None)
    if not other or rec.get('free_kill'):
        return None
    gap = (first['p'] - other['p']) * 100
    if gap < 0:
        return None
    if gap < 1:
        return f"与{_short(other['label'],8)}偏好接近"
    return f"偏好比{_short(other['label'],7)}高 {gap:.0f} 个百分点"


def _combat_compare(sh, gs, rec):
    """Compare printed costs and effects only. No prediction of shuffled cards."""
    cs = gs['combat_state']
    hand = cs['hand']
    energy = cs['player']['energy']
    first = rec['options'][0]
    for option in rec['options'][1:]:
        if option['label'] == first['label']:
            continue
        match = re.fullmatch(r'play (\d+) t(n|\d+)', option['input'])
        if not match:
            continue
        pos = int(match[1])
        card = hand[pos]
        slot = None if match[2] == 'n' else int(match[2])
        enemy = None if slot is None else cs['monsters'][slot]
        cost, block, damage = live_combat._read_card(sh,card,pos,slot,enemy)
        name = _short(card['name'],6)
        if cost is None or not 0 <= cost <= energy:
            continue
        left = energy-cost
        if block and block > 0:
            return f'改用{name}可挡 {block}，余 {left} 费'
        if damage and damage > 0:
            return f'换{name}每段 {damage}，余 {left} 费'
        return f'改用{name}后按牌面余 {left} 费'
    if first['input'].startswith('play '):
        player = cs['player']
        total = live_combat._threat(gs,cs['monsters']) if cs.get('monsters') else None
        if total is not None and total > player['block']:
            return f"若不再防守，当前缺口 {total-player['block']}"
    return None


def _probe(net, sh, gs, rec, cands):
    """One HP counterfactual, with the same legal actions and no world rollout."""
    if (net is None or rec.get('free_kill') or len(cands)<2 or
            rec['kind'] not in ('MAP','CAMPFIRE','CARD_REWARD','SHOP') or gs.get('combat_state')):
        return None
    from sts_bridge.net import greedy_action
    hp, maximum = gs['current_hp'], gs['max_hp']
    test = max(1, hp-10) if hp > 10 else min(maximum, hp+10)
    if not 0 < hp <= maximum or test == hp:
        return None
    if list(map(int, sh.observation()['scalars'][0,2:6])) != [gs['act'],gs['floor'],hp,maximum]:
        return None
    env = sh.env.copy()
    env.set_hp(test)
    obs = env.observation()
    mask = obs['mask'][0]
    if int(obs['scalars'][0,4]) != test or not (mask == sh.mask()).all():
        return None
    top = int(greedy_action(net.logits(obs, mask)))
    if top not in dict(cands):
        return None
    alt = next((o for o in rec['options'] if o['action']==top), None)
    label = alt['label'] if alt else None
    if top != rec['top'] and not label and rec['kind'] in ('CAMPFIRE','MAP','CARD_REWARD'):
        from sts_bridge import advisor
        label = advisor.describe(dict(cands)[top],rec['kind'],gs)
    result = '首选不变' if top == rec['top'] else '改选'+_short(label,9) if label else '首选会改变'
    return f'若为 {test} 血，{result}'


def explain(net, sh, gs, rec, cands):
    if (not rec or not rec.get('options') or rec['options'][0]['action'] != rec['top']
            or gs.get('class') != 'IRONCLAD' or (gs.get('selfsts') or {}).get('language') != 'ZHS'):
        return []
    cues = live_combat.explain(sh,gs,rec) if rec['kind']=='COMBAT_TURN' else outside(gs,rec)
    cues = [v for v in cues if v]
    if not cues and len(cands)>1 and not rec.get('free_kill'):
        cues = [f"当前有 {len(cands)} 个候选，按模型偏好排序"]
    rows = [(tag,_short(v)) for tag,v in zip(('依据','取舍'),cues)]
    contrast = _comparison(rec)
    if contrast:
        rows.append(('对比',contrast))
    try:
        probe = (_combat_compare(sh,gs,rec) if rec['kind']=='COMBAT_TURN'
                 else _probe(net,sh,gs,rec,cands))
    except Exception:
        probe = None
    if probe:
        rows.append(('试算',probe))
    return rows


def install(cls):
    """Attach before the first send. The async win-rate refresh reuses the same cues."""
    if getattr(cls, '_spire_explains', False):
        return
    original, lines = cls._recommend, cls._lines

    def enriched(self, sh, gs, kind, cands, command, eng):
        rec = original(self, sh, gs, kind, cands, command, eng)
        if not rec or not rec.get('lines') or self.planner is not None:
            return rec
        try:
            rec['explanation'] = explain(self.net,sh,gs,rec,cands)
            if rec['explanation']:
                rec['lines'] = self._lines(rec)
        except Exception as exc:
            rec.pop('explanation',None)
            self.log('SpireInsight: explanation unavailable ('+type(exc).__name__+')')
        return rec

    def panel(self, rec):
        paired = rec.get('paired')
        if paired:
            # Show exactly the compared actions, retaining per-action probabilities
            # and any upstream win estimates. Never aggregate duplicate cards.
            from sts_bridge.advisor import pct
            existing = {o['action']:o for o in rec['options']}
            options = [dict(existing.get(o['action'],o),label=o['name']) for o in paired['options']]
            shown = [(i,pct(o['p']) if o['p']>=.005 else '<1%')
                     for i,o in enumerate(paired['options'])]
            rec = dict(rec,options=options,shown=shown)
        out = lines(self,rec)
        if out:
            for tag,value in rec.get('explanation',()):
                out.append([[tag+'  ','gold' if tag in ('依据','取舍') else 'adv'],[value,'text']])
        return out

    # The upstream recommend() sends its first packet before returning. Extend
    # that packet in place only while it still belongs to this decision.
    recommend = getattr(cls,'recommend',None)
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace
    from . import live_pairs
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='spire-pairs')

    def compared(self, sh, msg, kind, cands, command, eng=None):
        rec = recommend(self,sh,msg,kind,cands,command,eng)
        previous = getattr(self,'_spire_future',None)
        if previous:
            previous.cancel()
        self._spire_future = None
        bind = getattr(self,'_spire_bind',None)
        pairable = kind in live_pairs.SUPPORTED and len(cands)>=2
        if (not rec or not rec.get('lines') or self.planner is not None or not cands
                or not (pairable or bind)):
            return rec

        def stale():
            return (self.stop.is_set() or rec.get('_spire_played') or self.rec is not rec or not self.last
                    or self.last['adv']['seq']!=rec.get('seq'))

        def failed(exc):
            if not isinstance(exc,Exception) and type(exc).__name__!='PanicException':
                raise exc
            self.log('SpireInsight: branch unavailable ('+type(exc).__name__+')')

        def refresh(config, seed, snap, gs, candidates, engine):
            try:
                if stale():
                    return
                # Native episodes must be created and consumed on one thread.
                mirror = estimate.Mirror(config,seed)
                mirror.sync(snap)
                ep = mirror.ep
                snapshot = SimpleNamespace(env=ep, observation=ep.observation,
                                           mask=lambda: ep.observation()['mask'][0])
                if stale():
                    return
                result = live_pairs.evaluate(self.net,snapshot,gs,rec,candidates,engine,stale)
                if not result:
                    return
                with self.lock:
                    if stale():
                        return
                    updated = dict(rec,paired=result,explanation=result['rows'])
                    rendered = self._lines(updated)
                    rec.update(paired=result,explanation=result['rows'],lines=rendered)
                    self.last['adv']['lines'] = rendered
                    self._dress()
                    if self.sender is not None:
                        self.sender.send(self.last)
            except BaseException as exc:
                failed(exc)

        try:
            from sts_bridge import estimate
            snap = estimate.snapshot(sh,sh.rng_sets)
            engine = (eng() if callable(eng) else eng) if kind=='SHOP' else None
            args = (sh.cfg,sh.seed_u64,snap,msg.get('game_state') or {},tuple(cands),engine)
            if pairable:
                self._spire_future = pool.submit(refresh,*args)
            if bind:
                bind(self,rec,*args)
        except BaseException as exc:
            failed(exc)
        return rec

    if recommend is not None:
        cls.recommend = compared
    cls._recommend, cls._lines = enriched, panel
    cls._spire_explains = True
