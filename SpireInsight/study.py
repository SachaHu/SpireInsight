"""Reproduce the held-out campfire research with the local Apotheosis v1.8.1 runtime."""

from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import cache
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import os
import statistics
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "Apotheosis-1.8.1"
CONFIG = {"sts": {"episode": "run", "neow_fraction": 1.0, "neow_ascension": 20, "final_act": True}}
COHORTS = {"discovery": tuple(range(1001, 1013)), "holdout": tuple(range(2001, 2013))}
POLICY_SHA256 = "c2013b6a9f78f9ae303b4f5d781064c20a7915caa0cbe88c8f6d22eff7f91a65"
REST, SMITH = 207, 208
MAX_PREFIX = 1600
MAX_ROLLOUT = 6000
MAX_SHORT = 500
MAX_VALUE = 96
WORLD_SEEDS = tuple(range(30101, 30107))
VALUE_MODELS = {"map_screen": "w_p3c10", "turn_start": "v_c10"}
VARIANTS = {"base": (False, False), "defend": (True, False), "no_potions": (False, True),
            "defend_no_potions": (True, True)}
SWEEP_DESIGN = {
    "sampling": "One first campfire with both REST and SMITH legal per original run seed.",
    "control": "Each intervention starts from the same observed campfire and re-reads the mask after editing.",
    "hp_grid": "Each integer 1..max_hp, measured independently within each intervention.",
    "preupgrade": "One native upgrade to the first upgradeable Defend_R in master-deck order.",
    "remove_potions": "Clear all currently occupied potion slots without taking a turn or discarding via policy.",
    "point_columns": ["hp", "greedy_action", "rest_probability", "smith_probability"],
    "actions": {"rest": REST, "smith": SMITH},
    "max_prefix_steps": MAX_PREFIX,
}
ROLLOUT_DESIGN = {
    "seeds": list(WORLD_SEEDS), "max_steps_short": MAX_SHORT, "max_steps_full": MAX_ROLLOUT,
    "max_plies_value": MAX_VALUE, "value_target": "Heart victory",
    "comparison": "Smith minus rest within a shared freshly determinized world.",
    "endpoints": "First cleared combat for short runs and terminal state for the declared full worlds.",
}


def load_runtime():
    """Load real weights once per worker, with bounded BLAS parallelism."""
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    sys.path.insert(0, str(ROOT / "python"))
    if version("self-sts-engine") != "1.8.1":
        raise RuntimeError("The study requires self-sts-engine 1.8.1.")
    if model_hash("pi3c10") != POLICY_SHA256:
        raise ValueError("Unexpected pi3c10 weights")

    global EnvEpisode, World, follow, greedy_action, network_mask, obs_digest, recoverable, won
    global Net, np, POLICY, SCHEMA, CAMPFIRE, POTION_ID, OPTION_ENTITY
    import numpy as np
    from sts_bridge.mirror import obs_digest, recoverable
    from sts_bridge.net import Net, greedy_action
    from sts_bridge.shadow import network_mask
    from sts_bridge.winif import World, follow, won
    from sts_env import VecEnv
    from sts_env._native import EnvEpisode

    POLICY = Net.load(ROOT / "models" / "pi3c10")
    SCHEMA = VecEnv(1, num_threads=1).schema()
    CAMPFIRE = SCHEMA.enums["decision_kind"].index("CAMPFIRE")
    POTION_ID = SCHEMA.col("potions", "potion_id")
    OPTION_ENTITY = SCHEMA.col("options", "content_id")


def read_scalars(observation, *columns):
    return tuple(int(observation["scalars"][0, SCHEMA.col("scalars", column)]) for column in columns)


def read_potions(observation):
    return [int(row[POTION_ID]) for row in observation["potions"][0] if row[POTION_ID] > 0]


def rest_and_smith(observation, mask):
    """Verify the action seats against the campfire's semantic option rows."""
    options = observation["options"][0, :2, OPTION_ENTITY]
    return bool(mask[REST] and mask[SMITH] and tuple(options) == (1, 2))


def point(episode):
    observation = episode.observation()
    mask = network_mask(episode, observation["mask"][0])
    logits = POLICY.logits(observation, mask)
    if not rest_and_smith(observation, mask):
        raise RuntimeError("Rest and Smith no longer match the campfire action seats.")
    weights = np.exp(logits.astype(float) - np.max(logits[mask != 0]))
    weights[mask == 0] = 0
    probabilities = weights / weights.sum()
    hp, = read_scalars(observation, "hp")
    return [hp, int(greedy_action(logits)), float(probabilities[REST]), float(probabilities[SMITH])]


def describe_sweep(points):
    if not points or any(row[0] != index for index, row in enumerate(points, 1)):
        raise ValueError("Every integer health starting at 1 must appear exactly once.")
    transitions = [
        {"hp": new[0], "from": old[1], "to": new[1]}
        for old, new in zip(points, points[1:]) if old[1] != new[1]
    ]
    if len(transitions) > 1:
        classification = "multiple"
    elif transitions:
        change = transitions[0]
        classification = "rest_to_smith" if (change["from"], change["to"]) == (REST, SMITH) else "other"
    elif points[0][1] == SMITH:
        classification = "always_smith"
    elif points[0][1] == REST:
        classification = "always_rest"
    else:
        classification = "other"
    return {
        "points": points,
        "transitions": transitions,
        "first_smith_hp": next((row[0] for row in points if row[1] == SMITH), None),
        "classification": classification,
    }


def locate_campfire(seed):
    episode = EnvEpisode(CONFIG, seed)
    prefix = []
    skipped = []
    while not episode.done:
        observation = episode.observation()
        decision, act, floor = read_scalars(observation, "decision_kind", "act", "floor")
        if decision == CAMPFIRE:
            mask = network_mask(episode, observation["mask"][0])
            if rest_and_smith(observation, mask):
                return episode, prefix, skipped, None
            skipped.append({"act": act, "floor": floor, "has_rest": bool(mask[REST]),
                            "has_smith": bool(mask[SMITH])})
        if len(prefix) >= MAX_PREFIX:
            return None, prefix, skipped, "prefix_limit"
        action = int(POLICY.greedy(observation, network_mask(episode, observation["mask"][0])))
        prefix.append(action)
        episode.step(action)
    return None, prefix, skipped, episode.terminal or ("truncated" if episode.truncated else "ended")


def edit(episode, variant, defend_index):
    copy = episode.copy()
    upgrade, remove_potions = VARIANTS[variant]
    if upgrade:
        copy.upgrade_card(defend_index)
    if remove_potions:
        copy.clear_potions()
    return copy


def scan(seed):
    try:
        episode, prefix, skipped, reason = locate_campfire(seed)
        if episode is None:
            return {"seed": seed, "excluded": reason, "steps": len(prefix), "skipped_campfires": skipped}
        observation = episode.observation()
        digest = obs_digest(observation)
        act, floor, hp, maximum = read_scalars(observation, "act", "floor", "hp", "max_hp")
        deck = episode.deck()
        defend_index = next((i for i, card in enumerate(deck)
                            if card["id"] == "Defend_R" and card["can_upgrade"]), None)
        potions = read_potions(observation)
        variants = {}
        for variant, (upgrade, remove_potions) in VARIANTS.items():
            if (upgrade and defend_index is None) or (remove_potions and not potions):
                continue
            copy = edit(episode, variant, defend_index)
            points = []
            for hp_input in range(1, maximum + 1):
                copy.set_hp(hp_input)
                points.append(point(copy))
            variants[variant] = describe_sweep(points)
        if obs_digest(episode.observation()) != digest or episode.deck() != deck:
            raise RuntimeError("The root campfire changed during an intervention.")
        boss_id, = read_scalars(observation, "act_boss_id")
        return {
            "id": f"seed-{seed}", "seed": seed, "act": act, "floor": floor, "hp": hp,
            "max_hp": maximum, "deck": deck, "prefix": prefix, "observation_digest": digest,
            "legal_actions": np.flatnonzero(network_mask(episode, observation["mask"][0])).tolist(),
            "defend_index": defend_index, "potions": potions, "boss_id": boss_id,
            "skipped_campfires": skipped, "variants": variants,
        }
    except BaseException as exc:
        if not recoverable(exc):
            raise
        return {"seed": seed, "excluded": "error", "error": f"{type(exc).__name__}: {exc}"}


def contrast(cases, left, right):
    """Compare paired variants within each run, giving each original seed equal weight."""
    rows = []
    for case in cases:
        variants = case["variants"]
        if left not in variants or right not in variants:
            continue
        before, after = variants[left], variants[right]
        point_pairs = list(zip(before["points"], after["points"], strict=True))
        delta = None
        if before["classification"] == after["classification"] == "rest_to_smith":
            delta = after["first_smith_hp"] - before["first_smith_hp"]
        rows.append({
            "case_id": case["id"], "threshold_delta_hp": delta,
            "greedy_changes": sum(a[1] != b[1] for a, b in point_pairs),
            "mean_smith_probability_delta": statistics.mean(b[3] - a[3] for a, b in point_pairs),
        })
    shifts = [row["threshold_delta_hp"] for row in rows if row["threshold_delta_hp"] is not None]
    return {
        "n": len(rows), "threshold_pair_n": len(shifts),
        "shift_down": sum(shift < 0 for shift in shifts),
        "shift_even": shifts.count(0), "shift_up": sum(shift > 0 for shift in shifts),
        "greedy_change_cases": sum(row["greedy_changes"] > 0 for row in rows),
        "mean_smith_probability_delta": (statistics.mean(row["mean_smith_probability_delta"] for row in rows)
                                         if rows else None),
        "by_case": rows,
    }


def summarize_cases(cases):
    base = [case["variants"]["base"] for case in cases]
    thresholds = [variant["first_smith_hp"] for variant in base if variant["classification"] == "rest_to_smith"]
    below, above, matches = [], [], []
    for case in cases:
        points = case["variants"]["base"]["points"]
        if len(points) >= 40 and points[39][1] != REST:
            below.append(case["id"])
        if len(points) >= 41 and points[40][1] != SMITH:
            above.append(case["id"])
        if len(points) >= 41 and (points[39][1], points[40][1]) == (REST, SMITH):
            matches.append(case["id"])
    return {
        "n": len(cases),
        "point_count": sum(len(variant["points"]) for case in cases for variant in case["variants"].values()),
        "shape_counts": dict(Counter(variant["classification"] for variant in base)),
        "non_simple_cases": [case["id"] for case in cases
                             if case["variants"]["base"]["classification"] != "rest_to_smith"],
        "threshold_min_hp": min(thresholds, default=None), "threshold_max_hp": max(thresholds, default=None),
        "threshold_median_hp": statistics.median(thresholds) if thresholds else None,
        "rule_41": {"n_at_40": sum(case["max_hp"] >= 40 for case in cases),
                    "n_at_41": sum(case["max_hp"] >= 41 for case in cases),
                    "non_rest_at_40": below, "non_smith_at_41": above, "local_matches": matches},
        "defend": contrast(cases, "base", "defend"),
        "potions": contrast(cases, "base", "no_potions"),
        "defend_with_no_potions": contrast(cases, "no_potions", "defend_no_potions"),
        "potions_with_defend": contrast(cases, "defend", "defend_no_potions"),
    }


def write_study(path, data):
    """Write complete JSON, keeping point arrays compact for the standalone web workbench."""
    sibling = path.with_suffix(".tmp")
    sibling.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n",
                       encoding="utf-8")
    sibling.replace(path)


def file_sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def model_hash(model):
    return file_sha256(ROOT / "models" / model / "agent.npz")


def discover(executor):
    data = {
        "schema_version": 1,
        "provenance": {
            "source": "offline_model_generated", "game": "Slay the Spire", "character": "Ironclad",
            "engine": version("self-sts-engine"), "model": "pi3c10",
            "model_sha256": model_hash("pi3c10"),
            "config": CONFIG,
        },
        "design": dict(SWEEP_DESIGN),
        "cohorts": {}, "summary": {}, "findings": [], "rollouts": [],
    }
    for cohort, seeds in COHORTS.items():
        cases, excluded = [], []
        for item in executor.map(scan, seeds):
            if "excluded" in item:
                excluded.append(item)
                print(cohort, item, flush=True)
            else:
                cases.append(item)
                print(cohort, item["id"], item["floor"], item["hp"], sorted(item["variants"]),
                      [(key, val["classification"], val["first_smith_hp"])
                       for key, val in item["variants"].items()], flush=True)
        data["cohorts"][cohort] = {"seeds": seeds, "cases": cases, "excluded": excluded}
        data["summary"][cohort] = summarize_cases(cases)
    return data


def replay_case(case):
    episode = EnvEpisode(CONFIG, case["seed"])
    for index, action in enumerate(case["prefix"]):
        obs = episode.observation()
        if not network_mask(episode, obs["mask"][0])[action] or episode.step(action):
            raise ValueError(f"Replay stopped at action {index} for {case['id']}.")
    if obs_digest(episode.observation()) != case["observation_digest"] or episode.deck() != case["deck"]:
        raise ValueError(f"Replay diverged at the root of {case['id']}.")
    return episode


def select_rollouts(cases, summary):
    """Select a large potion contrast and the reverse-sign Defend contrast from the holdout."""
    by_id = {case["id"]: case for case in cases}
    groups = []
    for contrast_name, variant in (("potions", "no_potions"), ("defend", "defend")):
        upward = [row for row in summary[contrast_name]["by_case"] if (row["threshold_delta_hp"] or 0) > 0]
        if not upward:
            continue
        selected = max(upward, key=lambda row: (row["threshold_delta_hp"], -by_id[row["case_id"]]["seed"]))
        case = by_id[selected["case_id"]]
        base_hp = case["variants"]["base"]["first_smith_hp"]
        edited_hp = case["variants"][variant]["first_smith_hp"]
        hp = min(max(41, base_hp), edited_hp - 1)
        for condition in ("base", variant):
            groups.append({
                "id": f"{case['id']}-{condition}-{hp}", "case_id": case["id"],
                "variant": condition, "hp": hp, "selection": contrast_name, "case": case,
                "full_worlds": [WORLD_SEEDS[0]] if contrast_name == "potions" and condition == "base" else [],
            })
    return groups


@cache
def critics():
    from sts_bridge.wtrack import refusal

    return tuple(
        Net.load(ROOT / "models" / model, SCHEMA) if refusal(ROOT / "models" / model, rows) is None else None
        for rows, model in VALUE_MODELS.items()
    )


def paired_branch(episode, action, full):
    wnet, vnet = critics()
    observation = episode.observation()
    act, floor, hp, turn = read_scalars(observation, "act", "floor", "hp", "turn")
    mask = network_mask(episode, observation["mask"][0])
    if not mask[action]:
        raise ValueError(f"Action {action} is unavailable in the reconstructed world.")
    episode.step(action)
    if wnet is None or vnet is None:
        estimate = {"p": None, "why": "critic_unavailable", "plies": 0}
    else:
        try:
            estimate = follow(episode.copy(), turn, floor, act, POLICY.greedy, wnet, vnet, "heart", MAX_VALUE)
        except BaseException as exc:
            if not recoverable(exc):
                raise
            estimate = {"p": None, "why": "error", "plies": None, "error": f"{type(exc).__name__}: {exc}"}

    actions = [action]
    entry, after = None, None
    trajectory = []
    while not episode.done:
        obs = episode.observation()
        act, floor, hp, turn = read_scalars(obs, "act", "floor", "hp", "turn")
        if not trajectory or (act, floor) != (trajectory[-1]["act"], trajectory[-1]["floor"]):
            gold, = read_scalars(obs, "gold")
            trajectory.append({"act": act, "floor": floor, "hp": hp, "gold": gold})
        if entry is None and turn > 0:
            entry = {"act": act, "floor": floor, "hp": hp}
        if entry is not None and turn == 0 and after is None:
            after = {"act": act, "floor": floor, "hp": hp}
        if not full and after is not None:
            result = {"stop": "next_combat_cleared", "terminal": None, "heart_win": None, "cut": None,
                      "act": act, "floor": floor, "hp": hp}
            break
        if len(actions) >= (MAX_ROLLOUT if full else MAX_SHORT):
            result = {"stop": "cut", "terminal": None, "heart_win": None, "cut": "step_limit",
                      "act": act, "floor": floor, "hp": hp}
            break
        move = int(POLICY.greedy(obs, network_mask(episode, obs["mask"][0])))
        actions.append(move)
        episode.step(move)
    else:
        # The native API has no decision or observation after a terminal step.
        terminal = episode.terminal
        cut = "engine_truncated" if episode.truncated else None
        win = None if cut else won(terminal, act, "heart")
        stop = "cut" if cut else "terminal"
        if not cut and not full and after is None:
            stop = "ended_before_next_combat_cleared"
        result = {"stop": stop, "terminal": terminal, "heart_win": win, "cut": cut,
                  "act": act, "floor": floor, "hp": None}
    return {"action": action, "value_estimate": estimate, "next_combat": {"entry": entry, "after": after},
            "outcome": result, "trajectory": trajectory, "actions": actions}


def run_pair(task):
    group, seed = task
    # Both variants rerun the same root before applying edits. Both branches copy that same sampled world.
    try:
        root = replay_case(group["case"])
        world = World(root, seed)
        variant = edit(world.base, group["variant"], group["case"]["defend_index"])
        variant.set_hp(group["hp"])
        sampled_point = point(variant)
        expected_point = group["case"]["variants"][group["variant"]]["points"][group["hp"] - 1]
        if sampled_point[:2] != expected_point[:2] or not np.allclose(
            sampled_point[2:], expected_point[2:], atol=1e-6, rtol=0
        ):
            raise ValueError(f"Resampling changed the root policy point: {sampled_point} != {expected_point}")
    except BaseException as exc:
        if not recoverable(exc):
            raise
        return {"seed": seed, "error": f"{type(exc).__name__}: {exc}", "branches": {}}

    branches = {}
    for label, action in (("rest", REST), ("smith", SMITH)):
        try:
            branches[label] = paired_branch(variant.copy(), action, seed in group["full_worlds"])
        except BaseException as exc:
            if not recoverable(exc):
                raise
            branches[label] = {"action": action, "error": f"{type(exc).__name__}: {exc}"}
    return {"seed": seed, "full": seed in group["full_worlds"], "branches": branches}


def summarize_pairs(pairs):
    """Persist paired counts and uncertainty without treating adjustments as extra run seeds."""
    estimands = {"value_difference": [], "next_combat_hp_difference": []}
    value_pairs = []
    complete = []
    next_combat_status = {"rest": Counter(), "smith": Counter()}
    for pair in pairs:
        rest = pair["branches"].get("rest", {})
        smith = pair["branches"].get("smith", {})
        rv, sv = [row.get("value_estimate", {}).get("p") for row in (rest, smith)]
        if rv is not None and sv is not None:
            estimands["value_difference"].append(sv - rv)
            value_pairs.append((rv, sv))
        rh, sh = [row.get("next_combat", {}).get("after") for row in (rest, smith)]
        if rh is not None and sh is not None:
            estimands["next_combat_hp_difference"].append(sh["hp"] - rh["hp"])
        rest_outcome, smith_outcome = [row.get("outcome", {}) for row in (rest, smith)]
        rw, sw = [row.get("heart_win") for row in (rest_outcome, smith_outcome)]
        if (pair.get("full") and rest_outcome.get("stop") == smith_outcome.get("stop") == "terminal"
                and not rest_outcome.get("cut") and not smith_outcome.get("cut")
                and isinstance(rw, bool) and isinstance(sw, bool)):
            complete.append({"seed": pair["seed"], "rest": rw, "smith": sw})
        for label, branch in (("rest", rest), ("smith", smith)):
            if branch.get("next_combat", {}).get("after") is not None:
                status = "cleared"
            elif branch.get("outcome", {}).get("cut"):
                status = "cut"
            elif branch.get("outcome", {}).get("heart_win") is not None:
                status = "terminal_before_clear"
            else:
                status = "error"
            next_combat_status[label][status] += 1
    summaries = {}
    for name, values in estimands.items():
        summaries[name] = {
            "n": len(values), "missing_pairs": len(pairs) - len(values),
            "mean_smith_minus_rest": statistics.mean(values) if values else None,
            "sample_sd": statistics.stdev(values) if len(values) > 1 else None,
            "min": min(values, default=None), "max": max(values, default=None),
        }
    return {
        **summaries, "full_run_pairs": complete, "next_combat_status": next_combat_status,
        "distinct_value_pairs": len(set(value_pairs)),
    }


def cached_pair_usable(pair, full):
    if pair.get("full") is not full or "error" in pair:
        return False
    allowed_stops = {"terminal", "cut"} if full else {"next_combat_cleared", "ended_before_next_combat_cleared", "cut"}
    for label, action in (("rest", REST), ("smith", SMITH)):
        branch = pair.get("branches", {}).get(label, {})
        outcome = branch.get("outcome", {})
        actions = branch.get("actions", [])
        if ("error" in branch or branch.get("action") != action or actions[:1] != [action]
                or len(actions) > (MAX_ROLLOUT if full else MAX_SHORT)
                or outcome.get("stop") not in allowed_stops):
            return False
        is_cut = outcome["stop"] == "cut"
        if is_cut != bool(outcome.get("cut")):
            return False
        is_terminal = outcome["stop"] in {"terminal", "ended_before_next_combat_cleared"}
        if is_terminal != isinstance(outcome.get("heart_win"), bool):
            return False
    return True


def rollouts(executor, data):
    groups = select_rollouts(data["cohorts"]["holdout"]["cases"], data["summary"]["holdout"])
    # Start the potentially long continuations with the other branches, then collect in the same order.
    previous_by_id = {group["id"]: group for group in data["rollouts"]}
    recorded = {}
    jobs = {}
    for group in groups:
        previous = previous_by_id.get(group["id"], {})
        if all(previous.get(key) == group[key] for key in group.keys() - {"case"}):
            recorded.update(((group["id"], pair["seed"]), pair) for pair in previous["pairs"])
        for seed in WORLD_SEEDS:
            key = group["id"], seed
            pair = recorded.get(key, {})
            if not cached_pair_usable(pair, seed in group["full_worlds"]):
                jobs[key] = executor.submit(run_pair, (group, seed))
    data["rollouts"] = []
    for group in groups:
        pairs = []
        for seed in WORLD_SEEDS:
            key = group["id"], seed
            pair = jobs[key].result() if key in jobs else recorded[key]
            pairs.append(pair)
        group = {key: val for key, val in group.items() if key != "case"}
        group["pairs"] = pairs
        group["summary"] = summarize_pairs(pairs)
        data["rollouts"].append(group)
        print(group["id"], group["summary"], flush=True)


def make_findings(data):
    cases = {}
    for name, cohort in data["cohorts"].items():
        for i, case in enumerate(cohort["cases"]):
            cases[case["id"]] = (f"/cohorts/{name}/cases/{i}", case)

    def ref(label, pointer, **location):
        return {"label": label, "pointer": pointer, **location}

    def case_ref(case_id, variant, hp=None, field=None):
        pointer, case = cases[case_id]
        pointer += f"/variants/{variant}"
        variant_labels = {"base": "原局面", "defend": "预升级防御", "no_potions": "清空药水"}
        label = f"种子 {case['seed']} · {variant_labels[variant]}"
        location = {"case_id": case_id, "variant": variant}
        if hp is not None:
            pointer += f"/points/{hp - 1}"
            label += f" · {hp} 血"
            location["hp"] = hp
        elif field is not None:
            pointer += f"/{field}"
        return ref(label, pointer, **location)

    holdout = data["summary"]["holdout"]
    r41 = holdout["rule_41"]
    rule_evidence = [
        ref("留出组 40 和 41 血逐例核对", "/summary/holdout/rule_41"),
        ref("留出组最低分界", "/summary/holdout/threshold_min_hp"),
        ref("留出组最高分界", "/summary/holdout/threshold_max_hp"),
    ]
    for name, hp in (("non_rest_at_40", 40), ("non_smith_at_41", 41)):
        rule_evidence.extend(case_ref(key, "base", hp) for key in r41[name][:1])
    observations = [{
        "id": "hp-is-local", "kind": "policy", "title": "41 血只能描述个别局面",
        "observation": (
            f"留出组中，40 血有 {len(r41['non_rest_at_40'])}/{r41['n_at_40']} 个局面首选休息以外的动作，"
            f"41 血有 {len(r41['non_smith_at_41'])}/{r41['n_at_41']} 个局面首选升级以外的动作。"
            f"单次从休息转向升级的分界覆盖 {holdout['threshold_min_hp']}–{holdout['threshold_max_hp']} 血。"
        ),
        "hypothesis": "在自己的篝火复查当前血量附近的几个点，再看其他动作有没有进入首选。",
        "limits": "同一模型在固定的铁甲战士 A20H 首个合格篝火上给出的偏好，反映所测局面。",
        "evidence": rule_evidence,
    }]

    for key, variant, title, hypothesis, limit in (
        ("defend", "defend", "预升级防御通常小幅移动分界，也能让升级变晚",
         "看剩余可升级牌和未来房间的压力。它们可能改变这一点防御升级带来的边际收益。",
         "这里只升级牌组里第一张可升级的防御，没有评估其他防御牌或所有升级候选。"),
        ("potions", "no_potions", "随身药水可以改变同一血量下的首选",
         "先辨认可随下一战使用的资源，再看血量。部分药水可能改变模型接受低血量的意愿。",
         "干预一起移除了所有药水，不能归因于单瓶药水，也不能推出应当囤药。"),
    ):
        stat = holdout[key]
        evidence = [ref("发现组配对统计", f"/summary/discovery/{key}"),
                    ref("留出组配对统计", f"/summary/holdout/{key}")]
        observation = (f"留出组 {stat['threshold_pair_n']} 个可比较局面里，休息转升级的分界"
                       f"提前 {stat['shift_down']} 个、不变 {stat['shift_even']} 个、推迟 {stat['shift_up']} 个。")
        complete = [m for m in stat["by_case"] if m["threshold_delta_hp"] is not None]
        if complete:
            minimum = min(complete, key=lambda row: row["threshold_delta_hp"])
            maximum = max(complete, key=lambda row: row["threshold_delta_hp"])
            for row in (maximum, minimum):
                before = cases[row["case_id"]][1]["variants"]["base"]["first_smith_hp"]
                after = before + row["threshold_delta_hp"]
                observation += f"种子 {cases[row['case_id']][1]['seed']} 的分界为 {before}→{after} 血。"
                evidence.extend((case_ref(row["case_id"], "base", before), case_ref(row["case_id"], variant, after)))
        observations.append({
            "id": key, "kind": "policy", "title": title, "observation": observation,
            "hypothesis": hypothesis, "limits": limit, "evidence": evidence,
        })

    special = data["summary"]["discovery"]["non_simple_cases"]
    if special:
        observations.append({
            "id": "nonmonotone", "kind": "policy", "title": "找分界前先检查整条血量曲线",
            "observation": f"发现组有 {len(special)} 个基准局面偏离单次休息转升级的形态。",
            "hypothesis": "把第三个篝火动作或反向转换留在曲线上。只看半血附近可能漏掉这类情况。",
            "limits": "极低血量是编辑得到的反事实输入，模型在这些点上的首选仍需另行验证结局。",
            "evidence": [case_ref(key, "base", field="transitions") for key in special],
        })

    for index, group in enumerate(data["rollouts"]):
        stats = group["summary"]
        value = stats["value_difference"]
        hp = stats["next_combat_hp_difference"]
        complete = stats["full_run_pairs"]
        case_id = group["case_id"]
        variant = group["variant"]
        point_hp = group["hp"]
        estimate_text = (f"{value['n']} 对读数的击心估值差（升级减休息）均值为 "
                         f"{100 * value['mean_smith_minus_rest']:+.1f} 个百分点。"
                         if value["n"] else "击心估值缺失。")
        hp_text = (f"双方均打完下一战的 {hp['n']} 对样本中，战后血量差均值为 "
                   f"{hp['mean_smith_minus_rest']:+.1f}。"
                   if hp["n"] else "没有双方均打完下一战的配对样本。")
        smith_deaths = stats["next_combat_status"]["smith"].get("terminal_before_clear", 0)
        if smith_deaths:
            hp_text += f"另外 {smith_deaths} 条升级分支在下一战结束前终局。"
        terminal_text = (f"完整续跑 {len(complete)} 对，休息分支击心 {sum(row['rest'] for row in complete)} 次，"
                         f"升级分支击心 {sum(row['smith'] for row in complete)} 次。"
                         if complete else "该条件没有完整的击心结局对照。")
        observations.append({
            "id": group["id"], "kind": "rollout", "title": case_ref(case_id, variant, point_hp)["label"],
            "observation": estimate_text + hp_text + terminal_text,
            "hypothesis": "结合战后血量与击心估值看权衡。路线和随机数消耗可以在强制动作后分叉。",
            "limits": ("这些世界来自一个特意选出的原始局面。该组每个动作在各世界读取"
                       "到相同的价值头估值，结局来自实际续跑。"
                       if stats["distinct_value_pairs"] == 1 else
                       "这些世界来自一个特意选出的原始局面。估值来自 W/V，结局来自实际续跑。"),
            "evidence": [case_ref(case_id, variant, point_hp), ref("配对原始记录", f"/rollouts/{index}/pairs"),
                         ref("配对结果汇总", f"/rollouts/{index}/summary")],
        })
    return observations


def validate_resume(data, engine):
    provenance = data["provenance"]
    if (data["schema_version"] != 1 or provenance["engine"] != engine or provenance["config"] != CONFIG
            or provenance["model"] != "pi3c10" or provenance["model_sha256"] != POLICY_SHA256
            or provenance["source"] != "offline_model_generated"
            or any(data["design"].get(key) != expected for key, expected in SWEEP_DESIGN.items())
            or set(data["cohorts"]) != set(COHORTS)):
        raise ValueError("Resume file does not match the sweep design and runtime.")
    for name, seeds in COHORTS.items():
        cohort = data["cohorts"][name]
        recorded = sorted(row["seed"] for row in cohort["cases"] + cohort["excluded"])
        if cohort["seeds"] != list(seeds) or recorded != list(seeds):
            raise ValueError(f"Resume file has an incomplete or incompatible {name} cohort.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=HERE / "study.json")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--resume", action="store_true", help="Use completed cohort sweeps in the output file.")
    parser.add_argument("--sweeps-only", action="store_true", help="Stop once both cohorts have been swept.")
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be positive.")
    if model_hash("pi3c10") != POLICY_SHA256:
        raise ValueError("Local pi3c10 weights do not match the benchmark export.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    data = None
    if args.resume:
        data = json.loads(args.output.read_text(encoding="utf-8"))
        validate_resume(data, version("self-sts-engine"))
    with ProcessPoolExecutor(max_workers=args.workers, initializer=load_runtime) as executor:
        if data is None:
            data = discover(executor)
        data["summary"] = {key: summarize_cases(cohort["cases"]) for key, cohort in data["cohorts"].items()}
        if not args.sweeps_only:
            local_critics = {
                rows: {"model": model, "sha256": model_hash(model) if
                       (ROOT / "models" / model / "agent.npz").is_file() else None}
                for rows, model in VALUE_MODELS.items()
            }
            if (data["provenance"].get("critics") != local_critics
                    or data["design"].get("rollouts") != ROLLOUT_DESIGN):
                data["rollouts"] = []
            data["design"]["rollouts"] = dict(ROLLOUT_DESIGN)
            data["provenance"]["critics"] = local_critics
            rollouts(executor, data)
        data["findings"] = make_findings(data)
        write_study(args.output, data)


if __name__ == "__main__":
    main()
