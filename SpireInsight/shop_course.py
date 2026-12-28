"""Replay saved shop pairs and extend selected baskets through their first battle."""
from __future__ import annotations

from collections import Counter
from functools import cache
import gzip
import json
from pathlib import Path

from . import batch, coach, strategy, timeline as t
from .capture import observation_digest

OUT = Path(__file__).with_suffix(".json")
HOLDOUT = (7250, 7251, 7252, 7253)
FIRST_BATTLE_NODES = (21, 273, 630)
LIMIT = 110
HOLDOUT_SCAN_LIMIT = 280
NAMES = {**strategy.CARDS, "Blood for Blood": "以血还血"}


def _basket(ep):
    observation = ep.observation()
    _, schema, _, names = t.runtime()
    state = strategy._state(observation, schema, names)
    return dict(
        **t._scalars(observation, ("act", "floor", "hp", "gold")),
        deck=sorted(Counter(
            (card["id"], card["upgrades"], card["misc"], card["bottled"])
            for card in ep.deck()
        ).items()),
        relics=sorted(tuple(map(int, row)) for row in observation["relics"][0] if row[0]),
        belt=list(state["potions"].items()),
        keys=state["keys"],
    )


def _saved_branch(world, side):
    ep = world.copy()
    for action in side["actions"]:
        if ep.step(action):
            return ep, None
    if side["stop"] != "map":
        return ep, None
    if t._kind(ep.observation()) != "map":
        raise ValueError("Recorded shop exit did not replay")
    basket = _basket(ep)
    saved = side["end"]
    if any(basket[k] != saved[k] for k in ("floor", "hp", "gold")) or (
        len(basket["belt"]) != saved["potions"] or
        sum(count for _, count in basket["deck"]) != saved["deck_size"]
    ):
        raise ValueError("Recorded shop exit dimensions changed")
    return ep, basket


def _next(ep, actions):
    obs = ep.observation()
    mask = t._actions(ep, obs)[0]
    action = int(t.runtime()[0].net.greedy(obs, mask))
    actions.append(action)
    return action


def _battle(ep, basket, route_action):
    result = dict(stop="step_limit", begin=None, end=None, path=[], actions=[], potions=[])
    if basket is None:
        result["stop"] = "shop_boundary_missing"
        return result
    _, schema, layout, names = t.runtime()
    from sts_env.layout import VERBS

    for _ in range(LIMIT):
        obs = ep.observation()
        state = strategy._state(obs, schema, names)
        here = t._scalars(obs, ("act", "floor", "hp", "gold"))
        kind = t._kind(obs)
        if result["begin"] is not None and (not state["turn"] or here["floor"] != result["begin"]["floor"]):
            result.update(stop="combat_exit", end=dict(here, kind=kind, belt=list(state["potions"].items())))
            return result
        if kind == "map":
            action = route_action if not result["actions"] else _next(ep, result["actions"])
            if not result["actions"]:
                if action not in t._actions(ep, obs)[1]:
                    result["stop"] = "route_unavailable"
                    return result
                result["actions"].append(action)
            result["path"].append(dict(**{k: here[k] for k in ("act", "floor")}, action=action,
                                       node=[i for i, row in enumerate(obs["map"][0]) if int(row[2]) & 2]))
        else:
            if state["turn"] and result["begin"] is None:
                result["begin"] = dict(here, room=state["room"], enemies=state["enemies"],
                                       enemy_hp=[int(row[3]) for row in obs["monsters"][0] if row[0]],
                                       belt=list(state["potions"].items()))
            action = _next(ep, result["actions"])
        if VERBS[layout["verb"][action]] == "USE_POTION":
            result["potions"].append([len(result["actions"]) - 1, state["potions"][layout["src_row"][action]]])
        if ep.step(action):
            terminal, cut, _ = t._finish(ep, here["act"])
            result["stop"] = cut or terminal
            return result
    return result


def _compare(a, b):
    if any(row["stop"] != "combat_exit" for row in (a, b)):
        return dict(status="missing_boundary")
    for key in ("act", "floor", "room", "enemies", "enemy_hp"):
        if a["begin"][key] != b["begin"][key]:
            return dict(status="encounter_mismatch")
    if a["path"] != b["path"]:
        return dict(status="path_mismatch")
    if any(a["end"][key] != b["end"][key] for key in ("act", "floor", "kind")):
        return dict(status="exit_mismatch")
    return dict(status="matched", hp=a["end"]["hp"] - b["end"]["hp"],
                combat_hp=(a["end"]["hp"] - a["begin"]["hp"]) - (b["end"]["hp"] - b["begin"]["hp"]),
                potion_uses=len(a["potions"]) - len(b["potions"]))


def _extend(a, b, basket_a, basket_b, route_action):
    left = _battle(a, basket_a, route_action)
    right = _battle(b, basket_b, route_action)
    return dict(a=left, b=right, first_map_action=route_action, comparison=_compare(left, right))


def _basket_state(a, b):
    if a is None or b is None or (a["act"], a["floor"]) != (b["act"], b["floor"]):
        return "missing_boundary"
    return "same" if a == b else "different"


def _bundled(trace, report):
    ep = t.runtime()[0].episode(trace["config"], trace["seed"])
    shops = {}
    for node, row in zip(trace["nodes"], report["rows"], strict=True):
        exp = row["experiment"]
        index = node["index"]
        if node["kind"] == "shop" and exp["pairs"]:
            obs = ep.observation()
            if node["observation"] != observation_digest(obs):
                raise ValueError("Shop observation differs from replay")
            sample = dict(observation=node["observation"], a=exp["a"], b=exp["b"], pairs=[])
            shops[str(index)] = sample
            for pair in exp["pairs"]:
                world = ep.copy()
                world.determinize(int(pair["seed"]))
                if observation_digest(world.observation()) != node["observation"]:
                    raise ValueError("Hidden world altered the visible shop")
                a, basket_a = _saved_branch(world, pair["a"])
                b, basket_b = _saved_branch(world, pair["b"])
                replayed = dict(world=pair["seed"], basket_a=basket_a, basket_b=basket_b,
                                status=_basket_state(basket_a, basket_b),
                                stops=[pair[side]["stop"] for side in ("a", "b")],
                                actions=[pair[side]["actions"] for side in ("a", "b")])
                sample["pairs"].append(replayed)
                if index in FIRST_BATTLE_NODES and replayed["status"] == "different":
                    route = next(n["chosen"] for n in trace["nodes"][index:]
                                 if n["kind"] == "map" and n["floor"] == node["floor"])
                    replayed["battle"] = _extend(a, b, basket_a, basket_b, route)
            if index == 19:
                skip, = [action for action, command in ep.engine_actions() if command == "skip"]
                sample["leave"] = _experiment(ep, exp["a"], skip, trace["seed"])
            print(index, [p["status"] for p in sample["pairs"]], flush=True)
        if ep.step(node["chosen"]):
            break
    return shops


def _to_map(ep, first):
    actions = [first]
    for _ in range(30):
        if ep.step(actions[-1]):
            return dict(actions=actions, stop="terminal", basket=None)
        if t._kind(ep.observation()) == "map":
            return dict(actions=actions, stop="map", basket=_basket(ep))
        _next(ep, actions)
    return dict(actions=actions[:-1], stop="step_limit", basket=None)


def _experiment(ep, buy, skip, seed):
    from sts_bridge.winif import world_seeds

    digest = observation_digest(ep.observation())
    result = dict(observation=digest, a=buy, b=skip, pairs=[])
    for world_seed in world_seeds(82719, seed, 2):
        world = ep.copy()
        world.determinize(world_seed)
        if observation_digest(world.observation()) != digest:
            raise ValueError("Hidden world altered the visible shop")
        a, b = world.copy(), world.copy()
        left, right = _to_map(a, buy), _to_map(b, skip)
        pair = dict(world=str(world_seed), a=left, b=right,
                    status=_basket_state(left["basket"], right["basket"]))
        if left["basket"] is not None and right["basket"] is not None:
            route = _next(b, [])
            pair["battle"] = _extend(a, b, left["basket"], right["basket"], route)
        result["pairs"].append(pair)
    return result


def _holdout(seed):
    ep = t.runtime()[0].episode(t.CONFIG, seed)
    prefix = []
    from sts_env.layout import VERBS

    layout = t.runtime()[2]
    for _ in range(HOLDOUT_SCAN_LIMIT):
        obs = ep.observation()
        kind = t._kind(obs)
        action = _next(ep, prefix)
        if kind == "shop" and VERBS[layout["verb"][action]] == "SELECT_CARD":
            skip = [a for a, command in ep.engine_actions() if command == "skip"]
            if len(skip) == 1 and skip[0] in t._actions(ep, obs)[1]:
                labels = dict((a, t._label(a, cmd, obs, kind)) for a, cmd in ep.engine_actions())
                return dict(seed=seed, prefix=prefix[:-1], labels=[NAMES.get(labels[action], labels[action]), "离开商店"],
                            **_experiment(ep, action, skip[0], seed))
        if ep.step(action):
            break
    return dict(seed=seed, status="no_eligible_shop", prefix=prefix,
                stop="episode_ended" if ep.done else "scan_limit")


def _render_summary(pairs):
    battles = [p["battle"]["comparison"] for p in pairs if "battle" in p]
    matched = [b for b in battles if b["status"] == "matched"]
    deltas = [str(b["hp"]) for b in matched]
    if not battles:
        return ""
    detail = f"原有 {len(pairs)} 对中尝试延长 {len(battles)} 对，可比 {len(deltas)} 对"
    if deltas:
        uses = "、".join(str(b["potion_uses"]) for b in matched)
        detail += f"，战后生命差（前项减后项）为 {'、'.join(deltas)}，使用药水次数差为 {uses}"
    return f"追到首战结束，仅比较相同路线、同一敌阵和同类出口。{detail}。"


@cache
def _load():
    return json.loads(OUT.read_bytes())


def build_cards(trace, report):
    """Return observation-bound teaching cards for multichoice shop states."""
    data = _load()
    if (data["trace_sha256"] != batch.digest(batch.encode(trace)) or
        data["report_checksum"] != report.get("checksum")):
        return {}
    cards = {}
    for index, sample in data["shops"].items():
        node = trace["nodes"][int(index)]
        if node["observation"] != sample["observation"]:
            continue
        labels = report["rows"][int(index)]["description"]["labels"]
        counts = Counter(p["status"] for p in sample["pairs"])
        if labels[str(sample['a'])]=='查看商品':
            question = "先比较逛店后的整篮投入与直接离店留钱，再看下一场战斗需要什么。"
        else:
            question = "先比较离店的整篮物品与余额，再判断是购物顺序还是预算取舍。"
        detail = (f"{labels[str(sample['a'])]}／{labels[str(sample['b'])]}。此刻持有 {node['gold']} 金。"
                  f"可比离店样本中 {counts['same']} 对购物篮及生命相同，{counts['different']} 对有差异，"
                  f"{counts['missing_boundary']} 对终点缺失。")
        if index == "19":
            detail += ("两种顺序最终都买了无惧疼痛和炼狱之刃，各剩 124 金。"
                       "若先买一张会让另一张超出预算，才需按近期输出与已有消耗来源取舍。")
        if index == "21":
            detail += "删牌线剩 124 金，离店线留 199 金。短期缺输出时先核对删掉的牌在下一战还是否能用，长期再估算少抽到它的收益。"
        if index == "273":
            detail += "留钱线剩 229 金，购药线剩 175 金。眼前有危险战且药水有空位时，先比较药水能抵掉的损失与 54 金的后续用途。"
        text = question + detail + _render_summary(sample["pairs"])
        evidence = dict(sample)
        if "leave" in sample:
            text += "另测先买无惧疼痛再由策略续买／立即离店。" + _render_summary(sample["leave"]["pairs"])
            text += ("两组独立种子的买牌样本中，重振精神对离店为 −5、0 生命，以血还血对离店为 +5、−5。"
                     "另两种子在扫描步数内没有入选商店。")
            evidence["independent"] = data["holdout"]
        if any("battle" in p for p in sample["pairs"]) or "leave" in sample:
            text += "这些少量首战样本不支持外推整局胜负。"
        cards[index] = dict(text=text, evidence=evidence)
    return cards


def main():
    trace = t.timeline()
    report = json.loads(gzip.decompress(coach.REPORT.read_bytes()))
    data = dict(trace_sha256=batch.digest(batch.encode(trace)), report_checksum=report["checksum"],
                max_first_battle_actions=LIMIT, max_holdout_scan_actions=HOLDOUT_SCAN_LIMIT,
                runtime=t.runtime()[0].versions, shops=_bundled(trace, report),
                holdout=[_holdout(seed) for seed in HOLDOUT])
    batch.atomic(OUT, batch.encode(data))


if __name__ == "__main__":
    main()
