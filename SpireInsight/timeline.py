"""Offline decision trace and paired Apotheosis rollouts."""

from __future__ import annotations

import argparse
from collections import defaultdict
from functools import cache
import json
import math
from pathlib import Path
from statistics import mean, stdev

from .capture import PROBABILITY_TOLERANCE, Runtime, observation_digest


HERE = Path(__file__).resolve().parent
UPSTREAM = HERE.parent / "Apotheosis-1.8.1"
TRACE = HERE / "timeline.json"
ENGINE = "1.8.1"
MODEL = "pi3c10"
SOURCE = "offline_model"
CONFIG = {"sts": {"episode": "run", "neow_fraction": 1.0, "neow_ascension": 20, "final_act": True}}
RUN_SEED = 42
SAMPLING_SEED = 20261226  # independent of the replay's seed
MAX_STEPS = 2500
SHORT_STEPS = 400
MAX_PAIRS = 32
RESOURCES = ("act", "floor", "hp", "max_hp", "gold", "deck_size")
CAMPFIRE = ("", "休息", "升级", "力量训练", "移除牌", "挖掘", "回忆")
ROOMS = {"MONSTER": "普通战斗", "ELITE": "精英", "REST": "篝火", "SHOP": "商店", "TREASURE": "宝箱",
         "EVENT": "未知房间", "BOSS": "首领", "EMERALD": "燃烧精英"}


def timeline() -> dict:
    """Read the bundled complete model trace. This does not load the simulator."""
    return json.loads(TRACE.read_text(encoding="utf-8"))


@cache
def runtime():
    loaded = Runtime(UPSTREAM, UPSTREAM / "models" / MODEL)
    if loaded.versions["engine"] != ENGINE:
        raise RuntimeError(f"timeline requires self-sts-engine {ENGINE}")
    from sts_env import VecEnv, layout, vocab_names

    schema = VecEnv(1, num_threads=1).schema()
    return loaded, schema, layout.build_layout(), vocab_names()


@cache
def critic(name: str, rows: str):
    from sts_bridge.net import Net
    from sts_bridge.wtrack import refusal

    model = UPSTREAM / "models" / name
    if refusal(model, rows) is None and (model / "agent.npz").is_file():
        return Net.load(model, runtime()[1])
    return None


def _scalars(obs: dict, names) -> dict:
    schema = runtime()[1]
    return {key: int(obs["scalars"][0, schema.col("scalars", key)]) for key in names}


def _kind(obs: dict) -> str:
    code = _scalars(obs, ("decision_kind",))["decision_kind"]
    return runtime()[1].enums["decision_kind"][code].lower()


def _actions(ep, obs: dict):
    import numpy as np
    from sts_bridge.shadow import network_mask

    mask = network_mask(ep, obs["mask"][0])
    actions = np.flatnonzero(mask).tolist()
    inputs = dict(ep.engine_actions())
    if not actions or not set(actions).issubset(inputs):
        raise ValueError("engine inputs and policy mask disagree")
    return mask, actions, inputs


def _label(action: int, command: str, obs: dict, kind: str) -> str:
    from sts_env.layout import SRC_TABLES, VERBS

    _, schema, layout, names = runtime()
    verb = VERBS[layout["verb"][action]]
    table = SRC_TABLES[layout["src_table"][action]]
    row = layout["src_row"][action]
    if verb == "END_TURN":
        return "结束回合"
    if verb == "CONFIRM":
        return "确认" if kind.endswith("select") else "继续"
    if verb == "SKIP":
        return "跳过选牌" if kind == "card_reward" else "跳过"
    if table == "cards":
        cid, _, _, _, upgrades = obs["cards"][0, row, :5]
        if cid:
            label = names["card"][cid - 1] + "+" * max(0, int(upgrades))
            target = int(layout["tgt_row"][action])
            if target >= 0:
                mid = obs["monsters"][0, target, 0]
                if mid:
                    label += f" → {names['monster'][mid - 1]} #{target + 1}"
            return label
    if table == "potions":
        pid = obs["potions"][0, row, 1]
        if pid:
            return ("丢弃 " if verb == "DISCARD_POTION" else "使用 ") + names["potion"][pid - 1]
    if table == "options":
        option, content, p0, p1, p2 = map(int, obs["options"][0, row, :5])
        name = schema.enums["option_kind"][option]
        if name == "MAP":
            symbol = schema.enums["room_symbol"][p2]
            room = ROOMS.get(symbol, "房间")
            return room if symbol == "BOSS" else f"{room} · 第 {p0 + 1} 列"
        if name == "CAMPFIRE" and 0 < content < len(CAMPFIRE):
            return CAMPFIRE[content]
        if name in ("BOSS_RELIC", "SHOP_RELIC") and content:
            return names["relic"][content - 1]
        if name == "SHOP_POTION" and content:
            return names["potion"][content - 1]
        if name == "REWARD":
            if content in (2, 5):
                return f"领取 {p0} 金币"
            if content == 3 and p1:
                return names["relic"][p1 - 1]
            if content == 4 and p2:
                return names["potion"][p2 - 1]
            return {1: "打开卡牌奖励", 6: "翡翠钥匙", 7: "蓝宝石钥匙"}.get(content, command)
        if name == "CHEST":
            return "打开宝箱"
        if name == "SINGING_BOWL":
            return f"提高 {p0} 点生命上限"
    return command


def _policy(ep, obs: dict, kind: str) -> tuple[int, list[dict]]:
    import numpy as np
    from sts_bridge.net import greedy_action

    mask, actions, inputs = _actions(ep, obs)
    logits = runtime()[0].net.logits(obs, mask)
    scores = logits[actions].astype(float)
    weights = np.exp(scores - scores.max())
    options = [dict(action=a, label=_label(a, inputs[a], obs, kind), probability=round(float(p), 9))
               for a, p in zip(actions, weights / weights.sum(), strict=True)]
    return int(greedy_action(logits)), options


def _reason(obs: dict) -> str | None:
    sc = _scalars(obs, ("turn", "runic_dome"))
    if sc["turn"] and sc["runic_dome"]:
        return "determinizer_refuses_runic_dome"
    return None


def _finish(ep, act: int) -> tuple[str | None, str | None, bool | None]:
    from sts_bridge.winif import won

    if ep.truncated:
        return None, "engine_truncated", None
    terminal = ep.terminal
    if terminal is None:
        return "ENGINE_LOSS", None, False
    return terminal, None, won(terminal, act, "heart")


def generate() -> dict:
    """Capture every decision made by the bundled greedy policy on seed 42."""
    loaded = runtime()[0]
    from sts_env._native import EnvEpisode

    ep = EnvEpisode(CONFIG, RUN_SEED)
    nodes = []
    for index in range(MAX_STEPS):
        obs = ep.observation()
        kind = _kind(obs)
        preferred, options = _policy(ep, obs, kind)
        reason = _reason(obs) or ("no_alternative" if len(options)<2 else None)
        node = dict(index=index, kind=kind, **_scalars(obs, RESOURCES), chosen=preferred, preferred=preferred,
                    options=options, replayable=True, branchable=reason is None, reason=reason,
                    observation=observation_digest(obs), preference_disagreement=False,
                    value={"status": "missing", "reason": "not_recorded"})
        if kind == "campfire":
            node["deck"] = ep.deck()
        nodes.append(node)
        if ep.step(preferred):
            terminal, cut, win = _finish(ep, node["act"])
            if cut:
                raise RuntimeError(f"capture stopped at step {index + 1}: {cut}")
            return dict(schema=1, source=SOURCE, model=MODEL, engine=ENGINE, runtime=loaded.versions,
                        seed=RUN_SEED, config=CONFIG, terminal=terminal, win=win, steps=len(nodes), nodes=nodes)
    raise RuntimeError(f"capture exceeded {MAX_STEPS} steps")


def _check_node(ep, index: int, node: dict) -> None:
    obs = ep.observation()
    _, actions, _ = _actions(ep, obs)
    if node.get("index") != index or node.get("observation") != observation_digest(obs):
        raise ValueError(f"decision {index}: missing or changed observation")
    if [row.get("action") for row in node.get("options", [])] != actions or node.get("chosen") not in actions:
        raise ValueError(f"decision {index}: recorded actions and policy mask disagree")
    if node.get("kind") != _kind(obs) or _scalars(obs, RESOURCES) != {key: node.get(key) for key in RESOURCES}:
        raise ValueError(f"decision {index}: recorded visible resources or decision type disagree")
    if node["kind"] == "campfire" and node.get("deck") != ep.deck():
        raise ValueError(f"decision {index}: recorded deck disagrees")


def replay(index: int, data: dict | None = None):
    """Build the selected pre-action state and verify every recorded prefix decision."""
    data = timeline() if data is None else data
    if (data.get("schema"), data.get("source"), data.get("engine"), data.get("model")) != (1, SOURCE, ENGINE, MODEL):
        raise ValueError("unsupported timeline version, engine, source or policy")
    nodes = data.get("nodes", [])
    if len(nodes) != data.get("steps") or type(index) is not int or not 0 <= index < len(nodes):
        raise ValueError("timeline is incomplete or decision index is out of range")
    actual = runtime()[0].versions
    expected = data.get("runtime", {})
    for key in ("engine_sha256", "policy_code_sha256", "model_sha256", "model_metadata_sha256"):
        if actual[key] != expected.get(key):
            raise ValueError(f"timeline runtime mismatch: {key}")
    from sts_env._native import EnvEpisode

    ep = EnvEpisode(data["config"], data["seed"])
    for step, node in enumerate(nodes[:index + 1]):
        if ep.done:
            raise ValueError(f"episode ended before decision {step}")
        if not node.get("replayable"):
            raise ValueError(f"decision {step} cannot be replayed: {node.get('reason')}")
        _check_node(ep, step, node)
        if step < index:
            ep.step(node["chosen"])
    target = nodes[index]
    preferred, options = _policy(ep, ep.observation(), target["kind"])
    if preferred != target["preferred"] or any(
        not math.isclose(live["probability"], saved["probability"], abs_tol=PROBABILITY_TOLERANCE)
        for live, saved in zip(options, target["options"], strict=True)
    ):
        raise ValueError(f"decision {index}: recorded policy differs from replay")
    return ep


def verify(index: int) -> dict:
    data = timeline()
    ep = replay(index, data)
    node = data["nodes"][index]
    _, options = _policy(ep, ep.observation(), node["kind"])
    return {**node, "options": options, "verified": True}


def _edited(ep, kind: str, hp: int | None, card: int | None):
    if hp is None and card is None:
        return ep
    if kind != "campfire":
        raise ValueError("HP and deck edits are available only at a campfire")
    edited = ep.copy()
    if hp is not None:
        max_hp = _scalars(ep.observation(), ("max_hp",))["max_hp"]
        if type(hp) is not int or not 1 <= hp <= max_hp:
            raise ValueError(f"HP must be an integer from 1 to {max_hp}")
        edited.set_hp(hp)
    if card is not None:
        deck = ep.deck()
        if type(card) is not int or not 0 <= card < len(deck) or not deck[card]["can_upgrade"]:
            raise ValueError("card must be an upgradeable master-deck index")
        edited.upgrade_card(card)
    return edited


def _missing(reason: str, kind: str | None = None) -> dict:
    return dict(status="missing", probability=None, kind=kind, cut=reason)


def _estimate(obs: dict, mask, kind: str) -> dict:
    from sts_bridge.mirror import recoverable
    from sts_bridge.winif import sigmoid

    name, rows = ("w_p3c10", "map_screen") if kind == "map" else ("v_c10", "turn_start")
    try:
        net = critic(name, rows)
        if net is None:
            return _missing("critic_missing", kind)
        raw = float(net.forward(obs, mask, stack="macro")[1])
        if not math.isfinite(raw):
            return _missing("critic_error", kind)
        return dict(status="estimated", probability=sigmoid(raw), kind=kind, cut=None, model=name)
    except BaseException as exc:
        if not recoverable(exc):
            raise
        return _missing("critic_error", kind)


def _rollout(ep, action: int, short: bool, limit: int) -> dict:
    from sts_bridge.mirror import recoverable
    from sts_bridge.shadow import network_mask
    from sts_bridge.winif import turn_start

    policy = runtime()[0].net
    root = ep.observation()
    previous = _scalars(root, ("turn", "floor", "act"))
    fight_seen = previous["turn"] > 0
    resources = {}
    actions = []
    value = None
    end = terminal = won = cut = None
    stop = "cut"
    try:
        ep.step(action)
        actions.append(action)
        while True:
            if ep.done:
                terminal, cut, won = _finish(ep, previous["act"])
                if cut is None:
                    stop = "terminal"
                    if value is None:
                        value = _missing("terminal_before_estimate", "terminal")
                break
            obs = ep.observation()
            resource = _scalars(obs, RESOURCES)
            turn = _scalars(obs, ("turn",))["turn"]
            floor = resource["floor"]
            resources.setdefault((resource["act"], floor), resource)
            mask = network_mask(ep, obs["mask"][0])
            if value is None:
                if policy.map_screen(obs, mask):
                    value = _estimate(obs, mask, "map")
                elif turn_start(turn, floor, previous["turn"], previous["floor"]):
                    value = _estimate(obs, mask, "turn")
            if short and fight_seen and (turn == 0 or floor != previous["floor"]):
                stop, end = "combat_end", resource
                break
            if len(actions) >= limit:
                cut = "step_limit"
                break
            previous = dict(turn=turn, floor=floor, act=resource["act"])
            fight_seen |= turn > 0
            move = int(policy.greedy(obs, mask))
            ep.step(move)
            actions.append(move)
    except BaseException as exc:
        if not recoverable(exc):
            raise
        cut = "engine_error"
    return dict(terminal=terminal, won=won, cut=cut, stop=stop, end=end, steps=len(actions), actions=actions,
                resources=list(resources.values()), value=value if value is not None else _missing(cut or "no_checkpoint"))


def _world(root, seed: int, a: int, b: int, short: bool, limit: int) -> dict:
    from sts_bridge.mirror import recoverable

    try:
        expected = observation_digest(root.observation())
        sampled = root.copy()
        sampled.determinize(seed)
        if observation_digest(sampled.observation()) != expected:
            raise ValueError("determinization changed a public observation")
    except BaseException as exc:
        if not recoverable(exc):
            raise
        failed = dict(terminal=None, won=None, cut="determinization_error", stop="cut", end=None,
                      steps=0, actions=[], resources=[], value=_missing("determinization_error"))
        return dict(seed=str(seed), a=failed, b=failed.copy())
    return dict(seed=str(seed), a=_rollout(sampled.copy(), a, short, limit),
                b=_rollout(sampled.copy(), b, short, limit))


def _statistics(pairs: list, requested: int, bounds: tuple[float, float] | None = None) -> dict:
    differences = [a - b for a, b in pairs]
    n = len(differences)
    difference = mean(differences) if n else None
    se = stdev(differences) / math.sqrt(n) if n > 1 else None
    ci = None
    if bounds and n:
        lo, hi = bounds
        radius = (hi - lo) * math.sqrt(math.log(40) / (2 * n))
        ci = [max(lo, difference - radius), min(hi, difference + radius)]
    elif n >= 8 and se:
        # 2.365 is the largest two-sided 95% Student t critical value at n >= 8.
        ci = [difference - 2.365 * se, difference + 2.365 * se]
    reliable = bool(n == requested and n >= 8 and ci and (ci[0] > 0 or ci[1] < 0))
    return dict(paired=n, a=mean(a for a, _ in pairs) if n else None,
                b=mean(b for _, b in pairs) if n else None, mean_difference=difference,
                standard_error=se, ci95=ci, reliable=reliable)


def _resource_distribution(pairs: list) -> list:
    floors = defaultdict(list)
    for pair in pairs:
        a, b = ({(r["act"], r["floor"]): r for r in pair[side]["resources"]} for side in ("a", "b"))
        for key in a.keys() & b.keys():
            floors[key].append((a[key], b[key]))
    return [dict(act=act, floor=floor, n=len(lines), a={k: [a[k] for a, _ in lines] for k in RESOURCES[2:]},
                 b={k: [b[k] for _, b in lines] for k in RESOURCES[2:]})
            for (act, floor), lines in sorted(floors.items())]


def _summary(pairs: list, short: bool) -> dict:
    complete = [p for p in pairs if p["a"]["cut"] is None and p["b"]["cut"] is None]
    wins = [(int(p["a"]["won"]), int(p["b"]["won"])) for p in complete] if not short else []
    hp = [(p["a"]["end"]["hp"], p["b"]["end"]["hp"]) for p in complete
          if p["a"]["end"] is not None and p["b"]["end"] is not None]
    probs = [(p["a"]["value"]["probability"], p["b"]["value"]["probability"]) for p in pairs
             if p["a"]["value"]["probability"] is not None and p["b"]["value"]["probability"] is not None]
    win = _statistics(wins, len(pairs), (-1, 1))
    # Model estimates carry uncertainty from sampling and critic error. Only the former is measured here.
    value = _statistics(probs, len(pairs), (-1, 1))
    value["reliable"] = False
    return dict(paired=len(complete), cut=len(pairs) - len(complete), win_a=win["a"], win_b=win["b"],
                **{k: win[k] for k in ("mean_difference", "standard_error", "ci95", "reliable")},
                endpoint_hp=_statistics(hp, len(pairs)), value=value, resources=_resource_distribution(pairs))


def compare(index: int, a: int, b: int, n: int, hp: int | None = None, card: int | None = None,
            short: bool = False) -> dict:
    """Compare distinct legal actions in the same determinized worlds at one verified decision."""
    if type(n) is not int or not 1 <= n <= MAX_PAIRS:
        raise ValueError(f"paired sample count must be in 1..{MAX_PAIRS}")
    if type(a) is not int or type(b) is not int or a == b:
        raise ValueError("choose two distinct action IDs")
    if type(short) is not bool:
        raise ValueError("short must be true or false")
    ep = replay(index)
    from sts_bridge.winif import world_seeds

    obs = ep.observation()
    kind = _kind(obs)
    reason = _reason(obs)
    if reason is not None:
        raise ValueError(f"decision {index} cannot be branched: {reason}")
    edited = _edited(ep, kind, hp, card)
    preferred, options = _policy(edited, edited.observation(), kind)
    eligible = {row["action"] for row in options}
    if a not in eligible or b not in eligible:
        raise ValueError("a selected action is outside the edited state's policy mask")
    seeds = world_seeds(SAMPLING_SEED, index, n)
    limit = SHORT_STEPS if short else MAX_STEPS
    pairs = [_world(edited, seed, a, b, short, limit) for seed in seeds]
    result = dict(index=index, kind=kind, source=SOURCE, model=MODEL, engine=ENGINE, requested=n,
                horizon="combat" if short else "run", limit=limit, options=options, preferred=preferred,
                action_a=a, action_b=b, intervention=dict(hp=hp, card=card), sampling_seed=SAMPLING_SEED,
                seeds=[str(seed) for seed in seeds], pairs=pairs, summary=_summary(pairs, short))
    if short:
        from . import alignment
        result["alignment"] = alignment.check(result, edited)
        result["summary"]["endpoint_hp"] = result["alignment"]["hp"]
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("generate", help="capture the complete seed-42 run")
    create.add_argument("--output", type=Path, default=TRACE)
    selection = commands.add_parser("replay", help="verify a decision against the trace")
    selection.add_argument("index", type=int)
    branch = commands.add_parser("compare", help="run two alternatives from one verified decision")
    branch.add_argument("index", type=int)
    branch.add_argument("a", type=int)
    branch.add_argument("b", type=int)
    branch.add_argument("--pairs", type=int, default=2)
    branch.add_argument("--hp", type=int)
    branch.add_argument("--card", type=int)
    branch.add_argument("--short", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            data = generate()
            args.output.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
            output = {k: data[k] for k in ("source", "model", "engine", "seed", "steps", "terminal", "win")}
        elif args.command == "replay":
            output = verify(args.index)
        else:
            output = compare(args.index, args.a, args.b, args.pairs, args.hp, args.card, args.short)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(2, f"timeline: {exc}\n")
    print(json.dumps(output, ensure_ascii=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
