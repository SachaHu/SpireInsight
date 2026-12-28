"""Read-only tools pinned to a decision in the current workbench timeline."""

from collections import Counter

from . import timeline


PAIRS = 2
MAX_HP_SAMPLES = 8
MAX_UPGRADE_OPTIONS = 32
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "compare_actions",
            "description": (
                "对同一决策的两个合法动作做两组配对模拟。首手之后由同一策略续走。"
                "只对路径、敌阵和战斗出口一致的样本汇总战后生命。"
            ),
            "parameters": {
                "type": "object",
                "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
                "required": ["a", "b"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "probe_hp",
            "description": "只在营火可用。改变当前生命且固定可选动作，查询该测试点下的策略偏好。",
            "parameters": {
                "type": "object",
                "properties": {"hp": {"type": "integer", "minimum": 1}},
                "required": ["hp"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "scan_hp",
            "description": "可重放营火的生命敏感性扫描。取 2 到 8 个等距整数点，报告相邻已测点首选不同的区间，不假设单调。",
            "parameters": {
                "type": "object",
                "properties": {
                    "min_hp": {"type": "integer", "minimum": 1},
                    "max_hp": {"type": "integer", "minimum": 2},
                    "samples": {"type": "integer", "minimum": 2, "maximum": MAX_HP_SAMPLES},
                },
                "required": ["min_hp", "max_hp", "samples"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "probe_upgrade",
            "description": "可重放营火中，令两份副本处于相同生命，只预先升级一张可见牌，再比较营火首选。card_index 从 upgradeable_cards 选择。",
            "parameters": {
                "type": "object",
                "properties": {
                    "card_index": {"type": "integer", "minimum": 0},
                    "hp": {"type": "integer", "minimum": 1},
                },
                "required": ["card_index", "hp"],
                "additionalProperties": False,
            },
        },
    },
]


def _node(index, data):
    nodes = data["nodes"]
    if type(index) is not int or not 0 <= index < len(nodes) or nodes[index]["index"] != index:
        raise ValueError("不在当前时间轴的决策范围内")
    return nodes[index]


def _options(options):
    return [{key: option[key] for key in ("action", "label", "probability")} for option in options]


def _is_campfire(node):
    return node["kind"] == "campfire" and bool(node["replayable"])


def _upgradeable(deck):
    return [{"card_index": i, "card_id": card["id"], "upgrades": card["upgrades"]}
            for i, card in enumerate(deck) if card["can_upgrade"]][:MAX_UPGRADE_OPTIONS]


def context(index):
    """Select pre-action visible fields and policy preferences for export."""
    data = timeline.timeline()
    _node(index, data)
    node = timeline.verify(index)
    return {
        "index": index,
        "kind": node["kind"],
        **{key: node[key] for key in timeline.RESOURCES},
        "preferred": node["preferred"],
        "options": _options(node["options"]),
        "replay_source": "supplied_actions" if data.get("actor") == "supplied_actions" else "offline_model",
        "can_compare": bool(node["branchable"]),
        "can_probe_hp": _is_campfire(node),
        **({"upgradeable_cards": _upgradeable(node["deck"])} if _is_campfire(node) else {}),
    }


def _compare(index, node, a, b):
    actions = {option["action"] for option in node["options"]}
    if a == b or a not in actions or b not in actions:
        raise ValueError("请选择两项不同的合法动作")
    if not node["branchable"]:
        raise ValueError("这一步无法做配对推演")
    result = timeline.compare(index, a, b, PAIRS, short=True)
    audit = result["alignment"]
    reasons = Counter(pair["reason"] for pair in audit["pairs"] if pair["reason"])
    hp = audit["hp"]
    aligned = audit["strict"] and hp["paired"] == PAIRS and not reasons
    directional = None
    if aligned:
        differences = [pair["hp"] for pair in audit["pairs"]]
        directional = {
            "a_higher": sum(delta > 0 for delta in differences),
            "equal": sum(delta == 0 for delta in differences),
            "b_higher": sum(delta < 0 for delta in differences),
        }
    summary = (f"{PAIRS} 对模拟的首战结束平均生命分别为 {hp['a']} 和 {hp['b']}。"
               if aligned else f"两种动作的分支通过了 {hp['paired'] if audit['strict'] else 0}/{PAIRS} 对核验，未汇总战后生命。")
    return {
        "evidence": "paired_simulation",
        "status": "comparable" if aligned else "insufficient",
        "first_action_a": a,
        "first_action_b": b,
        "horizon": "combat_end",
        "worlds_requested": PAIRS,
        "worlds_matched": hp["paired"] if audit["strict"] else 0,
        "excluded_counts": dict(reasons),
        "hp": ({key: hp[key] for key in ("a", "b", "mean_difference")} if aligned else None),
        "hp_direction_counts": directional,
        "summary": summary,
        "limitations": "两组重采样短程推演。比较限于首场战斗的同类出口，结果无法估计整局胜率。",
    }


def _check_campfire(node, hp):
    if not _is_campfire(node):
        raise ValueError("目前只支持可重放的营火决策")
    if not 1 <= hp <= node["max_hp"]:
        raise ValueError("生命值超出该局面的有效范围")


def _label(options, action):
    return next(row["label"] for row in options if row["action"] == action)


def _same_actions(expected, options):
    return {row["action"] for row in expected} == {row["action"] for row in options}


def _probe_hp(index, data, node, hp):
    _check_campfire(node, hp)
    episode = timeline.replay(index, data)
    _, original = timeline._policy(episode, episode.observation(), node["kind"])
    sample = timeline._edited(episode, node["kind"], hp, None)
    preferred, options = timeline._policy(sample, sample.observation(), node["kind"])
    changed_actions = not _same_actions(original, options)
    evidence = {
        "evidence": "policy_hp_intervention",
        "status": "insufficient" if changed_actions else "comparable",
        "hp_before": node["hp"],
        "hp_after": hp,
    }
    if changed_actions:
        return {**evidence, "reason": "合法动作发生变化", "summary": "合法动作发生变化，无法比较偏好。"}
    return {
        **evidence,
        "preferred_before": node["preferred"],
        "preferred_after": preferred,
        "options_before": _options(original),
        "options_after": _options(options),
        "summary": (f"生命从 {node['hp']} 改为 {hp}，"
                    f"首选由「{_label(original, node['preferred'])}」变为「{_label(options, preferred)}」。"
                    if node["preferred"] != preferred else f"生命改为 {hp}，首选仍为「{_label(options, preferred)}」。"),
        "limitations": "这是单个生命测试点的策略偏好，无法据此确认阈值、胜率或模型内部理由。",
    }


def _scan_hp(index, data, node, min_hp, max_hp, samples):
    _check_campfire(node, min_hp)
    _check_campfire(node, max_hp)
    if not 2 <= samples <= MAX_HP_SAMPLES or max_hp - min_hp < samples - 1:
        raise ValueError("请选择有效的生命范围和 2 到 8 个不同样本点")
    root = timeline.replay(index, data)
    readings = []
    for i in range(samples):
        hp = min_hp + (max_hp - min_hp) * i // (samples - 1)
        sample = timeline._edited(root, node["kind"], hp, None)
        preferred, options = timeline._policy(sample, sample.observation(), node["kind"])
        same_actions = _same_actions(node["options"], options)
        readings.append({
            "hp": hp,
            "preferred": preferred if same_actions else None,
            "label": _label(options, preferred) if same_actions else None,
        })
    changes = [
        {"lower_hp": a["hp"], "upper_hp": b["hp"], "lower_choice": a["label"], "upper_choice": b["label"]}
        for a, b in zip(readings, readings[1:])
        if a["preferred"] is not None and b["preferred"] is not None and a["preferred"] != b["preferred"]
    ]
    matched = sum(row["preferred"] is not None for row in readings)
    summary = f"测试了 {len(readings)} 个生命点，{matched} 个可比。"
    if changes:
        summary += "首选变化见于 " + "、".join(
            f"{pair['lower_hp']}–{pair['upper_hp']} 血" for pair in changes
        ) + "。"
    elif matched >= 2:
        summary += "相邻已测可比点未观察到首选变化。"
    return {
        "evidence": "policy_hp_scan",
        "status": "comparable" if matched == len(readings) else "insufficient",
        "readings": readings,
        "observed_change_intervals": changes,
        "summary": summary,
        "limitations": "仅比较相邻的已测生命点。区间内可能有多次变化，未观察到变化的区间也可能存在翻转。",
    }


def _probe_upgrade(index, data, node, card_index, hp):
    _check_campfire(node, hp)
    root = timeline.replay(index, data)
    eligible = {row["card_index"]: row for row in _upgradeable(root.deck())}
    if card_index not in eligible:
        raise ValueError("请选择本局面列出的可升级卡牌")
    baseline = timeline._edited(root, node["kind"], hp, None)
    edited = timeline._edited(root, node["kind"], hp, card_index)
    before, options_before = timeline._policy(baseline, baseline.observation(), node["kind"])
    after, options_after = timeline._policy(edited, edited.observation(), node["kind"])
    evidence = {"evidence": "policy_upgrade_intervention", "hp": hp, "card": eligible[card_index]}
    if not _same_actions(node["options"], options_before) or not _same_actions(options_before, options_after):
        return {**evidence, "status": "insufficient", "summary": "合法动作发生变化，无法比较偏好。"}
    return {
        **evidence,
        "status": "comparable",
        "preferred_before": before,
        "preferred_after": after,
        "options_before": _options(options_before),
        "options_after": _options(options_after),
        "summary": (f"固定 {hp} 血，预先升级 {eligible[card_index]['card_id']} 后首选"
                    + (f"仍为「{_label(options_after, after)}」。" if before == after else
                       f"由「{_label(options_before, before)}」变为「{_label(options_after, after)}」。")),
        "limitations": "预先升级仅改变试算副本中的卡牌状态。它不代表已执行营火升级，也不能估计整局收益。",
    }


def call(index, name, args):
    """Execute a declared tool with validated parameters at the pinned decision."""
    function = next((tool["function"] for tool in TOOLS if tool["function"]["name"] == name), None)
    if function is None:
        raise ValueError("未知的教练分析工具")
    required = set(function["parameters"]["required"])
    if type(args) is not dict or args.keys() != required or any(type(v) is not int for v in args.values()):
        raise ValueError("工具参数不符合约定")
    data = timeline.timeline()
    node = _node(index, data)
    if name == "compare_actions":
        return _compare(index, node, **args)
    return {"probe_hp": _probe_hp, "scan_hp": _scan_hp, "probe_upgrade": _probe_upgrade}[name](
        index, data, node, **args
    )
