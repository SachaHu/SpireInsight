"""Local, one-factor policy experiments on a verified offline decision."""

from dataclasses import dataclass
import math

from . import timeline
from .capture import PROBABILITY_TOLERANCE, observation_digest


LIMITS = (
    "每项从同一决策、单独改动所列因素并重算 pi3c10。游戏状态干预使用引擎副本，"
    "观察探针只替换模型所见的公开数值、保留原合法动作。"
    "这里只测当前动作偏好与概率；后续结果、胜率和多因素交互需另行检验。"
)


@dataclass(frozen=True)
class _Trial:
    factor: str
    field: str
    before: int | str | None
    after: int | str | None
    slot: int | None = None
    probe: bool = False


class _UnmatchedTrial(ValueError):
    """An edit did not preserve the controls needed for action comparison."""


def _cost_trial(obs, ranking):
    from sts_env.layout import VERBS

    _, schema, layout, names = timeline.runtime()
    for action in ranking:
        if VERBS[layout["verb"][action]] != "PLAY":
            continue
        slot = int(layout["src_row"][action])
        row = obs["cards"][0, slot]
        cost = int(row[schema.col("cards", "cost_for_turn")])
        location = int(row[schema.col("cards", "loc")])
        position = int(row[schema.col("cards", "pos")])
        free = obs["cards_b"][0, slot, schema.col("cards_b", "free_to_play_once")]
        if location != schema.enums["loc"].index("HAND") or position != slot or cost < 0 or free:
            continue
        card = names["card"][int(row[schema.col("cards", "card_id")]) - 1]
        target = max(0, cost - 1) if cost else 1
        return _Trial(f"手牌 {card} 的本回合费用 {cost} → {target}", "cost", cost, target, slot)
    return None


def _trials(ep, obs, kind, ranking):
    _, schema, layout, names = timeline.runtime()
    state = timeline._scalars(obs, ("hp", "max_hp", "turn", "block", "potion_slots"))
    hp, max_hp, combat = state["hp"], state["max_hp"], state["turn"] > 0
    lower = max(1, hp - max(1, max_hp // 2))
    for target in dict.fromkeys((lower, max_hp)):
        if target != hp:
            yield _Trial(f"当前生命 {hp} → {target}", "hp", hp, target, probe=combat)

    if combat:
        block = state["block"]
        target = 0 if block else 8
        yield _Trial(f"玩家当前格挡 {block} → {target}", "block", block, target, probe=True)
        if kind == "combat_turn":
            cost = _cost_trial(obs, ranking)
            if cost is not None:
                yield cost
    elif kind != "deck_select":
        deck = ep.deck()
        starter = {"Defend_R", "Strike_R"}
        key = next((i for i in reversed(range(len(deck)))
                    if deck[i]["can_upgrade"] and deck[i]["id"] not in starter), None)
        defend = next((i for i, card in enumerate(deck)
                       if card["id"] == "Defend_R" and card["can_upgrade"]), None)
        for slot in (i for i in (key, defend) if i is not None):
            card = deck[slot]
            upgrades = card["upgrades"]
            yield _Trial(f"预先升级牌组中的 {card['id']}（第 {slot + 1} 张）",
                         "upgrade", upgrades, upgrades + 1, slot)

    belt = obs["potions"][0, :state["potion_slots"], schema.col("potions", "potion_id")].tolist()
    occupied = [i for i, potion in enumerate(belt) if potion]
    preferred = ranking[0]
    if layout["src_table"][preferred] == 2:
        picked = int(layout["src_row"][preferred])
        occupied.sort(key=lambda slot: slot != picked)
    if occupied:
        for slot in occupied[:2]:
            potion = names["potion"][belt[slot] - 1]
            yield _Trial(f"移除第 {slot + 1} 槽的 {potion}", "potion", potion, None, slot)
    elif belt and names["relic"].index("Sozu") + 1 not in obs["relics"][0, :, schema.col("relics", "relic_id")]:
        yield _Trial("在空药水腰带加入一瓶格挡药水", "potion", None, "Block Potion", 0)


def _apply(ep, obs, trial):
    _, schema, _, names = timeline.runtime()
    if trial.probe:
        probe = dict(obs, scalars=obs["scalars"].copy())
        probe["scalars"][0, schema.col("scalars", trial.field)] = trial.after
        return ep, probe

    clone = ep.copy()
    field, slot, target = trial.field, trial.slot, trial.after
    allowed = {"hashes"}
    if field == "hp":
        clone.set_hp(target)
        allowed.add("scalars")
    elif field == "upgrade":
        clone.upgrade_card(slot)
        previous, edited = ep.deck(), clone.deck()
        if (previous[:slot] != edited[:slot] or previous[slot + 1:] != edited[slot + 1:]
                or edited[slot]["id"] != previous[slot]["id"] or edited[slot]["upgrades"] != target):
            raise _UnmatchedTrial("升级后的牌组与指定卡位不符")
        allowed.update(("cards", "cards_b", "counts"))
    elif field == "cost":
        row = obs["cards"][0, slot]
        base = int(row[schema.col("cards", "cost")])
        modified = bool(obs["cards_b"][0, slot, schema.col("cards_b", "cost_modified")])
        clone.set_card_cost("hand", slot, base, target, modified, target != base)
        allowed.update(("cards", "cards_b", "mask", "counts", "scalars"))
    elif field == "potion":
        if target is None:
            if clone.remove_potion(slot) != trial.before:
                raise _UnmatchedTrial("移除的药水与指定槽位不符")
        elif not clone.obtain_potion(target):
            raise _UnmatchedTrial("指定的空槽未能装入药水")
        allowed.update(("potions", "options", "mask", "counts"))

    updated = clone.observation()
    np = timeline.runtime()[0].np
    if clone.rng() != ep.rng() or any(
        not np.array_equal(obs[name], updated[name]) for name in obs.keys() - allowed
    ):
        raise _UnmatchedTrial("引擎副本还改动了未指定的状态")
    if field == "hp":
        expected = obs["scalars"].copy()
        expected[0, schema.col("scalars", "hp")] = target
        valid = np.array_equal(expected, updated["scalars"])
    elif field == "potion":
        column = schema.col("potions", "potion_id")
        expected = obs["potions"][0, :, column].copy()
        expected[slot] = names["potion"].index(target) + 1 if target else 0
        valid = np.array_equal(expected, updated["potions"][0, :, column])
    elif field == "cost":
        expected = obs["cards"].copy()
        expected[0, slot, schema.col("cards", "cost_for_turn")] = target
        valid = np.array_equal(expected, updated["cards"])
    else:
        valid = not np.array_equal(obs["cards"], updated["cards"])
    if not valid:
        raise _UnmatchedTrial("重读引擎观察后，指定变化未得到验证")
    return clone, updated


def _action_identity(obs, action, command):
    """Compare the meaning of a shared action ID, including its source and target."""
    from sts_env.layout import SRC_TABLES

    _, schema, layout, _ = timeline.runtime()
    source = SRC_TABLES[layout["src_table"][action]]
    row = layout["src_row"][action]
    if source == "cards":
        cols = ("card_id", "loc", "pos", "upgrades", "misc", "group")
    elif source == "potions":
        cols = ("potion_id",)
    elif source == "options":
        cols = ("kind", "content_id", "p0", "p1", "p2", "p3", "p4", "p5", "p6", "ref_row")
    else:
        cols = ()
    subject = tuple(int(obs[source][0, row, schema.col(source, c)]) for c in cols)
    target_row = layout["tgt_row"][action]
    target = () if target_row < 0 else tuple(
        int(obs["monsters"][0, target_row, schema.col("monsters", c)]) for c in ("monster_id", "spawn")
    )
    return command, subject, target


def _distribution(logits, actions):
    runtime = timeline.runtime()[0]
    np = runtime.np
    indices = sorted(actions)
    scores = logits[indices].astype(float)
    if not np.all(np.isfinite(scores)):
        raise ValueError("policy produced a non-finite action score")
    weights = np.exp(scores - scores.max())
    probabilities = dict(zip(indices, (float(p) for p in weights / weights.sum()), strict=True))
    legal_logits = np.full_like(logits, -1e9)
    legal_logits[indices] = logits[indices]
    preferred = int(runtime.greedy(legal_logits))
    rank = sorted(indices, key=lambda action: -probabilities[action])
    return preferred, probabilities, rank


def _result(trial, baseline, changed, original, logits, actions, inputs, obs, kind):
    preferred, probabilities, rank = _distribution(logits, actions)
    _, base_prob, base_rank = baseline
    candidates = set(actions)
    shared = set(base_rank) & candidates
    removed = sorted(set(base_rank) - candidates)
    added = sorted(candidates - set(base_rank))
    available = original in shared
    name = timeline._label(preferred, inputs[preferred], obs, kind)
    shared_before = shared_after = None
    shared_preference = None
    shared_flipped = None
    if available and len(shared) > 1:
        shared_base, before, _ = _distribution(changed, shared)
        shared_preference, after, _ = _distribution(logits, shared)
        shared_before, shared_after = before[original], after[original]
        shared_flipped = shared_preference != shared_base
    return dict(
        factor=trial.factor, type="observation_probe" if trial.probe else "game_edit",
        changes=dict(field=trial.field, before=trial.before, after=trial.after, slot=trial.slot),
        before=base_prob[original], after=probabilities.get(original, 0.0),
        before_rank=base_rank.index(original) + 1, after_rank=rank.index(original) + 1 if available else None,
        original_available=available, preferred=preferred, preferred_label=name, flipped=preferred != original,
        comparison="action_set_changed" if added or removed else "same_actions",
        added_actions=[dict(action=a, label=timeline._label(a, inputs[a], obs, kind)) for a in added],
        removed_actions=removed, ranking=[[a, probabilities[a]] for a in rank],
        shared_before=shared_before, shared_after=shared_after, shared_preferred=shared_preference,
        shared_flipped=shared_flipped,
    )


def _summary(tests):
    if not tests:
        return "这一步没有通过状态与动作一致性检查的因素实验。"
    changed = [test for test in tests if test["shared_before"] is not None]
    if not changed:
        return f"检验了 {len(tests)} 个因素，原首选缺席或共享合法动作不足，无法比较偏好。"
    strongest = max(changed, key=lambda test: (
        bool(test["shared_flipped"]), abs(test["shared_after"] - test["shared_before"])
    ))
    before, after = strongest["shared_before"], strongest["shared_after"]
    mode = "观察探针" if strongest["type"] == "observation_probe" else "游戏状态干预"
    flips = sum(test["shared_flipped"] is True for test in tests)
    return (
        f"检验了 {len(tests)} 项。只比较共享合法动作，{flips} 项使首选改变。"
        f"{mode}「{strongest['factor']}」下，原首选概率由 {before:.1%} 变为 {after:.1%}。"
    )


def analyze(ep, node: dict) -> dict:
    """Measure real pi3c10 distributions while leaving the pre-action episode unchanged."""
    timeline._check_node(ep, node["index"], node)
    obs, kind = ep.observation(), node["kind"]
    mask, actions, inputs = timeline._actions(ep, obs)
    if len(actions) == 1:
        return dict(status="forced", summary="此处仅有一个合法动作，无偏好可比较。",
                    limits=LIMITS, tests=[], skipped=[], forward_count=0)

    runtime = timeline.runtime()[0]
    logits = runtime.net.logits(obs, mask)
    baseline = _distribution(logits, actions)
    preferred, probabilities, ranking = baseline
    if preferred != node["preferred"] or any(
        not math.isclose(probabilities[row["action"]], row["probability"], abs_tol=PROBABILITY_TOLERANCE)
        for row in node["options"]
    ):
        raise ValueError(f"decision {node['index']}: recorded policy differs from attribution baseline")

    tests, skipped = [], []
    before_actions = {a: _action_identity(obs, a, inputs[a]) for a in actions}
    probe_order = [preferred, *(a for a in ranking if a != preferred)]
    for trial in _trials(ep, obs, kind, probe_order):
        try:
            altered, observation = _apply(ep, obs, trial)
            new_mask, new_actions, new_inputs = timeline._actions(altered, observation)
            for action in before_actions.keys() & set(new_actions):
                if before_actions[action] != _action_identity(observation, action, new_inputs[action]):
                    raise _UnmatchedTrial(f"动作 {action} 的语义或输入命令改变")
            if trial.probe and new_actions != actions:
                raise _UnmatchedTrial("观察探针的合法动作改变")
        except _UnmatchedTrial as exc:
            skipped.append(dict(factor=trial.factor, reason=str(exc)))
            continue
        except ValueError:
            skipped.append(dict(factor=trial.factor, reason="引擎拒绝此改动或无法验证其合法动作"))
            continue

        updated = runtime.net.logits(observation, new_mask)
        tests.append(_result(trial, baseline, logits, preferred, updated, new_actions, new_inputs, observation, kind))

    if observation_digest(ep.observation()) != node["observation"]:
        raise RuntimeError(f"decision {node['index']}: attribution changed its original episode")
    return dict(status="measured" if tests else "unavailable", summary=_summary(tests),
                limits=LIMITS, tests=tests, skipped=skipped, forward_count=len(tests) + 1)
