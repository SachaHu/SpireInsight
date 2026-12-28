"""Two short Chinese combat cues from public, pre-action information only."""
from functools import cache
import re

from .decisions import CARD_RULES, POTION_RULES


@cache
def _names():
    from sts_env import _native
    return _native.vocab_names()


def _read_card(sh, card, pos, slot, target):
    """Read the Steam 1.6 hand table, never future draws, RNG or hidden intents."""
    if sh is None:
        return None, None, None
    obs = sh.observation()
    row = obs['cards'][0, pos]
    ids = _names()
    if not (row[0] and row[1] == 1 and row[2] == pos and row[4] == card.get('upgrades')
            and ids['card'][int(row[0])-1] == card.get('id')):
        return None, None, None
    cost = 0 if obs['cards_b'][0, pos, 4] else int(row[6])
    damage = None
    if target:
        enemy = obs['monsters'][0, slot]
        if (enemy[0] and enemy[2] == slot and ids['monster'][int(enemy[0])-1] == target.get('id')
                and enemy[3] == target.get('current_hp') and enemy[5] == target.get('block')):
            damage = int(obs['hand_dmg'][0, pos, slot])
    return cost, int(row[10]), damage


def _threat(gs, monsters):
    relics = gs.get('relics')
    if not isinstance(relics, list) or any(not r.get('id') or r['id'] == 'Runic Dome' for r in relics):
        return None
    total = 0
    for m in monsters:
        if m.get('is_gone') or m.get('half_dead') or m.get('current_hp') == 0:
            continue
        intent = m.get('intent')
        if intent in ('BUFF', 'DEBUFF', 'STRONG_DEBUFF', 'DEFEND', 'DEFEND_BUFF',
                      'DEFEND_DEBUFF', 'ESCAPE', 'SLEEP', 'STUN'):
            continue
        if intent not in ('ATTACK', 'ATTACK_BUFF', 'ATTACK_DEBUFF', 'ATTACK_DEFEND'):
            return None
        hit, n = m.get('move_adjusted_damage'), m.get('move_hits')
        if type(hit) is not int or hit < 0 or type(n) is not int or n < 1:
            return None
        total += hit*n
    return total


def _pressure(total, block):
    if total is None:
        return '意图不明，先核对防守余量'
    if not total:
        return '当前未见攻击，可考虑进攻或铺垫'
    if total > block:
        return f'来袭 {total}，已有 {block} 格挡，还差 {total-block}'
    return f'当前 {block} 格挡可覆盖来袭 {total}'


def explain(sh, gs, rec):
    """Describe a tactical tradeoff, not an inferred private model rationale."""
    if rec.get('kind') != 'COMBAT_TURN':
        return []
    option = next((o for o in rec.get('options', []) if o.get('action') == rec.get('top')), None)
    combat = gs.get('combat_state')
    if not option or not combat:
        return []
    move = option.get('input') or ''
    player = combat.get('player') or {}
    block, energy = player.get('block'), player.get('energy')
    if type(block) is not int or type(energy) is not int:
        return []
    monsters = combat.get('monsters') or []
    total = _threat(gs, monsters) if monsters else None
    pressure = _pressure(total, block)
    hand = combat.get('hand') or []
    if move == 'end':
        playable = sum(c.get('is_playable') is True for c in hand)
        return [pressure, f'结束将放弃当前可打的 {playable} 张牌' if playable else
                f'剩 {energy} 能量，注意回合末效果']
    if move.startswith('discard_potion '):
        return ['腾出药水栏，代价是失去这瓶药']
    match = re.fullmatch(r'(play|potion) (\d+) t(n|\d+)', move)
    if not match:
        return []
    pos = int(match[2])
    if match[1] == 'potion':
        potions = gs.get('potions') or []
        if pos >= len(potions):
            return []
        return [POTION_RULES.get(potions[pos].get('id'), '现在用药会减少后续储备'), pressure]
    if pos >= len(hand):
        return []
    slot = None if match[3] == 'n' else int(match[3])
    if slot is not None and slot >= len(monsters):
        return []
    target = monsters[slot] if slot is not None else None
    if target and (target.get('is_gone') or target.get('half_dead') or not target.get('current_hp')):
        return []
    card = hand[pos]
    key = card.get('id')
    cost, gain, damage = _read_card(sh, card, pos, slot, target)
    if cost is None:
        cost = card.get('cost')
    budget = ''
    if type(cost) is int and 0 <= cost <= energy:
        budget = f'按牌面花 {cost} 费，可留 {energy-cost} 能量'
    elif cost == -1:
        budget = f'当前 {energy} 能量，注意 X 费投入'
    rule = CARD_RULES.get(key)
    if gain and gain > 0 and total is not None and total > block:
        gap = total-block
        after = f'仍差 {gap-gain}' if gap > gain else '可补足缺口'
        return [pressure, f'牌面加 {gain} 格挡，{after}']
    if key == 'Bash':
        powers = {p.get('id') for p in (target or {}).get('powers', [])}
        if 'Artifact' in powers:
            return ['目标有人工制品，易伤可能被抵消', pressure]
        return ['先挂易伤，后续攻击同一目标可增伤', budget or pressure]
    if key == 'Body Slam':
        return [f'伤害取决于格挡，当前有 {block} 点', pressure]
    if key == 'Defend_R':
        return [pressure, budget or '增加格挡，减轻本回合防守压力']
    if target and damage is not None and damage > 0:
        hp, armor = target['current_hp'], target['block']
        detail = f'目标 {hp} 血 {armor} 格挡，牌面每段 {damage}'
        if rec.get('free_kill'):
            return [detail, '斩杀规则优先，检查击杀与反伤']
        if key in ('Strike_R', 'Swift Strike', 'Bludgeon'):
            if damage >= hp+armor:
                return [detail, '账面伤害足够，留意减伤或复活']
            if total is not None and total > block and target.get('intent','').startswith('ATTACK'):
                return [detail, '压低攻击者血量，仍需考虑防守']
            return [detail, pressure]
        return [rule or detail, detail if rule else pressure]
    return [rule or pressure, budget] if budget else [rule or pressure]
