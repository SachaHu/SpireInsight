"""Evidence-linked whole-run review from a complete offline timeline."""

from __future__ import annotations

from collections import Counter

from . import timeline as replay


KEYS = ("ruby_key", "emerald_key", "sapphire_key")
KEY_NAMES = dict(zip(KEYS, ("红宝石钥匙", "翡翠钥匙", "蓝宝石钥匙")))
ELITES = {"ELITE", "EMERALD"}
CARDS = {
    "AscendersBane": "进阶之灾", "Strike_R": "打击", "Defend_R": "防御",
    "Shockwave": "震荡波", "Feel No Pain": "无惧疼痛", "Dark Embrace": "黑暗之拥",
    "Second Wind": "重振精神", "Feed": "狂宴", "Reaper": "死亡收割",
    "Battle Trance": "战斗专注", "Barricade": "壁垒",
}
LIMITS = (
    "证据来自同一局离线模型重演。教学建议讨论可检查的取舍，策略动机与替代路线的效果需另行验证。",
    "血量变化是相邻可观察节点的净变化，可能同时包含治疗、自伤或引擎自动动作。",
    "每幕起止与血量低点以可重演的决策画面为准。终局动作之后没有可读决策画面，战后资源留空。",
)


def _evidence(*nodes):
    return sorted(set(node for node in nodes if node is not None))


def _lesson(topic, title, text, *nodes, timing="retrospective"):
    return dict(topic=topic, title=title, text=text, evidence=_evidence(*nodes), timing=timing)


def _card_name(card, upgrades=0):
    return CARDS.get(card, card) + "+" * upgrades


def _deck(ep):
    return Counter((card["id"], card["upgrades"]) for card in ep.deck())


def _cards(deck):
    return [
        dict(card=card, name=_card_name(card, upgrades), upgrades=upgrades, count=count)
        for (card, upgrades), count in sorted(deck.items())
    ]


def _deck_delta(before, after, purpose):
    added, removed = after - before, before - after
    upgrades = []
    if purpose == "UPGRADE":
        # Exact copies cancel first. Pair residual versions only for a replayed upgrade selection.
        for (card, old), before_count in sorted(removed.items()):
            for (new_card, new), after_count in sorted(added.items()):
                if new_card != card or new <= old:
                    continue
                count = min(before_count, after_count)
                if count:
                    upgrades.append(dict(card=card, name=_card_name(card, new), count=count,
                                         before=old, after=new))
                    removed[card, old] -= count
                    added[card, new] -= count
                    before_count -= count
    return dict(added=_cards(+added), upgraded=upgrades, removed=_cards(+removed))


def _resource(node):
    return {"node": node["index"], **{key: node[key] for key in replay.RESOURCES}}


def _state(obs, schema, names):
    visible = replay._scalars(obs, ("turn", "room_kind", "hp_lost_this_combat", *KEYS))
    potions = {
        slot: names["potion"][int(row[1]) - 1]
        for slot, row in enumerate(obs["potions"][0]) if row[0] and row[1]
    }
    enemies = [names["monster"][int(row[0]) - 1] for row in obs["monsters"][0] if row[0]]
    return dict(turn=visible["turn"], room=schema.enums["room_symbol"][visible["room_kind"]],
                hp_lost=visible["hp_lost_this_combat"], potions=potions, enemies=enemies,
                keys=[key for key in KEYS if visible[key]])


def _belt(potions):
    if potions is None:
        return None
    return [dict(slot=slot + 1, potion=potion) for slot, potion in potions.items()]


def _act(current, state, deck):
    return dict(
        act=current["act"], entry=current, exit=current, minimum=current,
        deck=dict(entry=_cards(deck), exit=[], added=[], upgraded=[], removed=[]),
        route=dict(rooms=[], elite_nodes=[], keys=[]),
        potions=dict(entry=_belt(state["potions"]), exit=[], events=[]),
        combats=[], campfires=[], shops=[], relics=[], card_rewards=dict(taken=0, skipped=0, other=0), lessons=[],
    )


def _map_options(obs, schema, layout, actions):
    from sts_env.layout import SRC_TABLES

    choices = []
    for action in actions:
        if SRC_TABLES[layout["src_table"][action]] != "options":
            continue
        option, _, x, y, room = map(int, obs["options"][0, layout["src_row"][action], :5])
        if schema.enums["option_kind"][option] == "MAP":
            choices.append(dict(action=action, symbol=schema.enums["room_symbol"][room],
                                column=x + 1 if x >= 0 else None, map_row=y + 1))
    return choices


def _route(act, node, next_node, state, following, obs, schema, layout):
    options = _map_options(obs, schema, layout, (row["action"] for row in node["options"]))
    selected = next((choice for choice in options if choice["action"] == node["chosen"]), None)
    if selected is None:
        return
    act["route"]["rooms"].append({
        **selected, "node": node["index"], "entry_node": next_node.get("node"),
        "floor": next_node.get("floor"), "actual_room": following["room"],
        "hp": node["hp"], "max_hp": node["max_hp"], "gold": node["gold"],
        "potions": _belt(state["potions"]), "alternatives": [row for row in options if row != selected],
    })
    if selected["symbol"] in ELITES:
        act["route"]["elite_nodes"].append(node["index"])


def _potion_changes(act, current, after, state, following, verb, row):
    before, later = state["potions"], following["potions"]
    used = row if verb in ("USE_POTION", "DISCARD_POTION") else None
    if used is not None:
        act["potions"]["events"].append(dict(
            kind="used" if verb == "USE_POTION" else "discarded", slot=used + 1,
            potion=before[used], node=current["node"], after_node=after.get("node"), floor=current["floor"],
            turn=state["turn"], hp=current["hp"], after_hp=after.get("hp"),
        ))
    if later is None:
        return
    for slot in sorted(before.keys() | later.keys()):
        if before.get(slot) == later.get(slot):
            continue
        common = dict(slot=slot + 1, node=current["node"], after_node=after["node"],
                      floor=current["floor"], turn=state["turn"])
        if slot in before and slot != used:
            act["potions"]["events"].append(dict(kind="removed", potion=before[slot], **common))
        if slot in later:
            act["potions"]["events"].append(dict(kind="acquired", potion=later[slot], **common))


def _combat_step(act, current, after, state, following, verb, card, potion, terminal):
    if not state["turn"]:
        return
    combats = act["combats"]
    if not combats or combats[-1]["closed"]:
        combats.append(dict(floor=current["floor"], room=state["room"], enemies=state["enemies"],
                            entry=current, minimum=current, last=current, end=None, end_reason=None,
                            turns=0, largest_drop=None, max_visible_hp_lost=0,
                            potion_nodes=[], plays={}, closed=False))
    fight = combats[-1]
    fight["last"] = current
    fight["turns"] = max(fight["turns"], state["turn"])
    fight["max_visible_hp_lost"] = max(fight["max_visible_hp_lost"], state["hp_lost"])
    if current["hp"] < fight["minimum"]["hp"]:
        fight["minimum"] = current
    if verb == "USE_POTION":
        fight["potion_nodes"].append(current["node"])
    if card in CARDS and verb == "PLAY":
        plays = fight["plays"].setdefault(card, dict(first=current["node"], count=0))
        plays["count"] += 1
        if card in ("Feed", "Reaper") and after.get("hp") is not None:
            gain = dict(node=current["node"], after_node=after["node"],
                        hp=current["hp"], after_hp=after["hp"],
                        max_hp=current["max_hp"], after_max_hp=after["max_hp"])
            if after["hp"] > current["hp"] or after["max_hp"] > current["max_hp"]:
                plays.setdefault("gains", []).append(gain)
    same_room = (current["act"], current["floor"]) == (after.get("act"), after.get("floor"))
    if same_room:
        drop = current["hp"] - after["hp"]
        if drop > 0 and (not fight["largest_drop"] or drop > fight["largest_drop"]["hp"]):
            fight["largest_drop"] = dict(hp=drop, node=current["node"], after_node=after["node"],
                                         turn=state["turn"], verb=verb,
                                         potion=potion if verb == "USE_POTION" else None)
    if terminal or not same_room or following["turn"] < state["turn"]:
        fight["closed"] = True
        fight["end_reason"] = "terminal" if terminal else "combat_end" if same_room else "room_changed"
        if same_room and not following["turn"]:
            fight["end"] = after


def _review_act(act):
    lessons = act["lessons"]
    deck = act["deck"]
    fire = next((row for row in act["campfires"] if row["choice"] == "升级" and row["can_rest"]), None)
    if fire:
        missing = fire["max_hp"] - fire["hp"]
        lessons.append(_lesson(
            "campfire", "在篝火比较恢复和升级",
            f"第 {fire['floor']} 层篝火有休息和升级两个选项，当前 {fire['hp']}/{fire['max_hp']} 血，"
            f"距满血还差 {missing} 点。可以把恢复空间和下一场战斗能用上的升级一起考虑。",
            fire["node"], timing="at_decision",
        ))
    fights = [fight for fight in act["combats"] if fight["largest_drop"]]
    if fights:
        fight = max(fights, key=lambda row: row["largest_drop"]["hp"])
        drop = fight["largest_drop"]
        end = fight["end"]
        then = f"，首个战后画面回到 {end['hp']} 血" if end else ""
        lessons.append(_lesson(
            "pressure", "回看本幕最大的单步净掉血",
            f"第 {fight['floor']} 层从 {fight['entry']['hp']} 血开打，"
            f"可观察低点为 {fight['minimum']['hp']} 血{then}。"
            f"单步净降 {drop['hp']} 血，复盘时从该动作前的手牌与药水看当时能提前做哪些准备。",
            fight["entry"]["node"], fight["minimum"]["node"], drop["node"], drop["after_node"],
            end["node"] if end else None,
        ))
    elite = next((room for room in act["route"]["rooms"]
                  if room["symbol"] in ELITES and any(row["symbol"] not in ELITES for row in room["alternatives"])),
                 None)
    if elite:
        stock = "、".join(row["potion"] for row in elite["potions"]) or "空"
        lessons.append(_lesson(
            "route", "看进精英前的准备",
            f"这一处地图可以走向精英或其他房间。当前 {elite['hp']}/{elite['max_hp']} 血，"
            f"药水库存为 {stock}。路线选择时可把保命资源与下一处篝火一起考虑。",
            elite["node"], timing="at_decision",
        ))
    for subject, title, question in (
        ("removed", "留意移除后少抽到什么", "核对被移除的牌和保留下来的即时输出与防御。"),
        ("added", "对照牌组的新增与实际出牌", "看新牌是否能在之后的战斗里补到所需的功能。"),
    ):
        events = deck[subject]
        if events:
            row = events[0]
            lessons.append(_lesson(
                "deck", title, f"第 {row['floor']} 层的牌组变化包括{row['name']}。{question}",
                *row["evidence"],
            ))
    relevant = [row for row in act["potions"]["events"] if row["kind"] == "used"]
    if relevant:
        bottle = relevant[0]
        lessons.append(_lesson(
            "potions", "把药水当作战斗资源一并复盘",
            f"本幕实际用了 {len(relevant)} 瓶药水，其中第 {bottle['floor']} 层第 {bottle['turn']} 回合"
            f"使用 {bottle['potion']}。可以对照当时的敌方意图、手牌与血量，检查用药时机。",
            bottle["node"], bottle["after_node"],
        ))


def _run_lessons(acts):
    lessons = []
    fights = [fight for act in acts for fight in act["combats"]]
    synergy = {"Dark Embrace", "Feel No Pain", "Second Wind"}
    fight = next((row for row in fights if synergy <= row["plays"].keys()), None)
    if fight:
        lessons.append(_lesson(
            "deck_engine", "消耗、抽牌与格挡在同场出现",
            f"第 {fight['floor']} 层实际打出了黑暗之拥、无惧疼痛和重振精神。"
            "重振精神消耗非攻击手牌，两张能力就位时，消耗可以带来抽牌和格挡。"
            "检查能力到手与部署的时间，能解释这套牌面对开场压力时的取舍。",
            *(fight["plays"][card]["first"] for card in sorted(synergy)),
        ))
    for card, topic, resource, title in (
        ("Feed", "hp_growth", "max_hp", "狂宴把部分击杀转换为后续生命上限"),
        ("Reaper", "recovery", "hp", "区分战中低点与后续恢复"),
    ):
        gains = [row for fight in fights for row in fight["plays"].get(card, {}).get("gains", [])
                 if row[f"after_{resource}"] > row[resource]]
        if gains:
            row = max(gains, key=lambda entry: entry[f"after_{resource}"] - entry[resource])
            metric = "当前血量" if resource == "hp" else "生命上限"
            lessons.append(_lesson(
                topic, title,
                f"在最明显的可观察样例中，打出{_card_name(card)}后{metric}从 "
                f"{row[resource]} 变为 {row[f'after_{resource}']}。"
                "把变动前后的画面都纳入复盘，再检查同一步内是否还有其他效果。",
                row["node"], row["after_node"],
            ))
    keys = [row for act in acts for row in act["route"]["keys"]]
    if {row["key"] for row in keys} == set(KEYS) and any(act["act"] == 4 for act in acts):
        lessons.append(_lesson(
            "keys", "把三把钥匙放进整局路线计划",
            "重演记录了三把钥匙各自入手，并进入第四幕。规划击心路线时同时核对燃烧精英、宝箱和篝火的机会成本。",
            *(row["node"] for row in keys),
        ))
    return lessons


def summarize(trace):
    """Verify and replay the recorded actions once, then produce a JSON-serializable strategy report."""
    identity = tuple(trace.get(key) for key in ("schema", "source", "engine", "model"))
    if identity != (1, replay.SOURCE, replay.ENGINE, replay.MODEL):
        raise ValueError("unsupported timeline version, engine, source or policy")
    nodes = trace.get("nodes")
    if not isinstance(nodes, list) or not nodes or len(nodes) != trace.get("steps"):
        raise ValueError("timeline is incomplete")

    from sts_env._native import EnvEpisode
    from sts_env.layout import SRC_TABLES, VERBS

    runtime, schema, layout, names = replay.runtime()
    for key in ("engine_sha256", "policy_code_sha256", "model_sha256", "model_metadata_sha256"):
        if runtime.versions[key] != trace.get("runtime", {}).get(key):
            raise ValueError(f"timeline runtime mismatch: {key}")
    ep = EnvEpisode(trace["config"], trace["seed"])
    acts = []
    act = None
    obs = ep.observation()
    state, deck = _state(obs, schema, names), _deck(ep)
    selection = []
    for index, node in enumerate(nodes):
        if not node.get("replayable"):
            raise ValueError(f"decision {index} cannot be replayed: {node.get('reason')}")
        replay._check_node(ep, index, node)
        current = _resource(node)
        if act is None or act["act"] != current["act"]:
            act = _act(current, state, deck)
            acts.append(act)
        act["exit"], act["potions"]["exit"] = current, _belt(state["potions"])
        if current["hp"] < act["minimum"]["hp"]:
            act["minimum"] = current

        action = node["chosen"]
        verb = VERBS[layout["verb"][action]]
        table, row = SRC_TABLES[layout["src_table"][action]], int(layout["src_row"][action])
        cid = int(obs["cards"][0, row, 0]) if table == "cards" else 0
        card = names["card"][cid - 1] if cid else None
        kind = node["kind"]
        if kind != "deck_select":
            selection = [index] if kind in ("campfire", "event", "shop", "boss_relic") else []
        purpose = schema.enums["select_purpose"][replay._scalars(obs, ("select_purpose",))["select_purpose"]]
        if kind == "deck_select" and verb == "SELECT_CARD":
            selection.append(index)
        label = None
        if kind in ("campfire", "boss_relic"):
            label = replay._label(action, dict(ep.engine_actions())[action], obs, kind)
        if kind == "boss_relic" and verb == "CHOOSE_OPTION":
            act["relics"].append(dict(node=index, name=label, added=0, removed=0, evidence=[index]))
        if kind == "card_reward":
            key = "taken" if verb == "SELECT_CARD" else "skipped" if verb == "SKIP" else "other"
            act["card_rewards"][key] += 1

        ended = ep.step(action)
        if ended != (index == len(nodes) - 1):
            raise ValueError(f"decision {index}: episode length differs from timeline")
        next_obs = None if ended else ep.observation()
        after = {} if ended else _resource(nodes[index + 1])
        following = dict(potions=None, keys=[], room=None, turn=0) if ended else _state(next_obs, schema, names)
        next_deck = _deck(ep)
        if deck != next_deck:
            delta = _deck_delta(deck, next_deck, purpose)
            deck_node = dict(node=index, after_node=after.get("node"), floor=node["floor"], source=kind,
                             evidence=_evidence(*selection, index, after.get("node")))
            for change, rows in delta.items():
                act["deck"][change].extend({**entry, **deck_node} for entry in rows)
            if act["relics"] and act["relics"][-1]["node"] in selection:
                relic = act["relics"][-1]
                for change in ("added", "removed"):
                    relic[change] += sum(row["count"] for row in delta[change])
                relic["evidence"] = _evidence(*relic["evidence"], *deck_node["evidence"])
        if kind == "campfire":
            rest = any(SRC_TABLES[layout["src_table"][row["action"]]] == "options" and
                       obs["options"][0, layout["src_row"][row["action"]], 1] == 1
                       for row in node["options"])
            act["campfires"].append(dict(**current, choice=label, can_rest=rest,
                                          after_node=after.get("node"), after_hp=after.get("hp")))
        if not ended and kind in ("shop", "deck_select") and state["room"] == "SHOP":
            spent = current["gold"] - after["gold"]
            if spent > 0:
                act["shops"].append(dict(node=index, after_node=after["node"], floor=node["floor"], spent=spent))
        if kind == "map":
            _route(act, node, after, state, following, obs, schema, layout)
        for key in following["keys"]:
            if key not in state["keys"]:
                act["route"]["keys"].append(dict(key=key, name=KEY_NAMES[key], node=index,
                                                 after_node=after["node"], floor=node["floor"]))
        _potion_changes(act, current, after, state, following, verb, row)
        _combat_step(act, current, after, state, following, verb, card, state["potions"].get(row), ended)
        if ended or current["act"] != after["act"]:
            act["deck"]["exit"] = _cards(next_deck)
        obs, state, deck = next_obs, following, next_deck

    terminal, cut, won = replay._finish(ep, act["act"])
    if cut or terminal != trace.get("terminal") or won is not trace.get("win"):
        raise ValueError("replayed terminal outcome differs from timeline")
    for act in acts:
        for fight in act["combats"]:
            del fight["closed"]
        _review_act(act)
    lessons = _run_lessons(acts)
    highlights = [
        _lesson(
            "relic", f"首领奖励 {row['name']} 改变了主牌组",
            f"领取及确认后，牌组加入 {row['added']} 张、失去 {row['removed']} 张。"
            "逐项检查替换结果，看看下一幕的抽牌、格挡与输出各由哪些牌承担。",
            *row["evidence"],
        )
        for act in acts for row in act["relics"] if row["added"] or row["removed"]
    ]
    pressure = next((row for act in reversed(acts) for row in act["lessons"] if row["topic"] == "pressure"), None)
    if pressure:
        highlights.append(pressure)
    return dict(
        schema=1, source=trace["source"], model=trace["model"], engine=trace["engine"], seed=trace["seed"],
        steps=len(nodes), terminal=terminal, win=won, verified=True,
        verification=dict(nodes=len(nodes), terminal=True, method="observations_and_legal_actions"), acts=acts,
        highlights=highlights, lessons=lessons, limits=list(LIMITS),
    )
