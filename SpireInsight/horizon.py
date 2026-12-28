"""Turn recorded paired rollouts into bounded strategic lessons."""

import argparse
import gzip
import json
from pathlib import Path

from . import alignment, batch


HERE = Path(__file__).resolve().parent
FIELDS = {"hp": "生命", "max_hp": "生命上限", "gold": "金币", "deck_size": "牌组张数"}

# Editorial hypotheses for the bundled trace. Numeric evidence is computed below.
BUNDLED_TRACE = "0e4be8fb4a3ba01408484d048d758108d47d32fec6a10f451158bef661804d25"
HOLDOUT_BASE = 20261227
HOLDOUT_STEPS = (71, 303, 314, 593, 940)
LESSONS = {
    21: ("给稳定抽牌预留购物预算", "删牌可以减少弱牌占用的抽牌位置，也挤占之后的买牌或买药预算。先判断删掉的牌是否还负责前期输出。"),
    27: ("先买到下一战的容错", "当前只有 50/75 生命，香蕉立刻填补缺口；若入场血量已高，生命上限更容易在后续治疗与幕间回复中兑现。"),
    71: ("群伤与额外能量解决不同卡手", "多个敌人能同时被打到时，顺劈斩更容易提前清场；需要同回合打出高费牌时，放血提供能量，但要求手上有值得打出的牌并承担掉血。"),
    193: ("先安排强化，再核算药水时机", "升级将持续影响后续抽到的牌，药水提供即时生命。先用药仍可能随后升级，先升级也可能留药到下一战。"),
    194: ("把升级给反复触发的防线或即时过牌", "无惧疼痛每次消耗多给 1 点格挡，要求先打出能力并有足够消耗次数；战斗专注改善抽牌，适合需要更早摸到输出或防御的回合。"),
    208: ("用下一段地图打破篝火平局", "两条路都先到篝火；比较升级与治疗机会后，再核对是否导向不同的战斗或钥匙。"),
    249: ("用抽牌可靠性对照每回合能量", "符文立方体需要掉血才补牌，咖啡滤杯提高每回合能量但禁用篝火休息。先看牌组能否把多出的能量变成伤害或格挡，再看治疗来源。"),
    270: ("多次抽牌的收益与一瓶药的上限", "删牌的回报随抽牌重复出现；攻击药水只用一次，但能解决一次危险回合。先看药位、离下一场硬战的距离和删牌后的输出密度。"),
    303: ("把诅咒的处理成本从额外金币里扣掉", "多拿的金币可以支持后续购物，悔恨占用抽牌并可能在回合末掉血；只有路线能及时提供消费或移除机会时，才容易兑现这笔交换。"),
    314: ("先比较第一场战斗在哪里发生", "精英路线先付战斗成本，篝火路线先获得整备机会。路线到了不同楼层时，记录各自的生命、金币和资源，问下一个共同节点还能保留多少。"),
    529: ("离首领越近，强化越看兑现速度", "升级改善近期战斗的一张牌，红钥匙保留终幕资格。仍有篝火时可以排定补钥匙，最后一处篝火则要先决定是否打终幕。"),
    530: ("额外能量与击杀成长需要不同窗口", "放血升级在能量紧张且有有效手牌时兑现，狂宴升级要把击杀留给它。用有无击杀机会和治疗来源检验两张牌的优先级。"),
    593: ("把回合间格挡与手牌消耗分开练", "壁垒要先抽到并打出，之后还要有余量格挡跨回合保留；恶魔之焰用当前手牌换爆发。可观察是否能度过壁垒启动回合，以及消耗后是否仍有足够防御。"),
    595: ("换掉基础牌后重数防御来源", "魔盒可能提升牌质，也可能降低基础格挡密度；金冠提供能量但收窄后续选牌。转化后先检查可打出的防御、启动速度和费用结构。"),
    598: ("少打精英也可能多打普通战斗", "两条路都先打普通怪，之后精英密度和最近篝火距离不同。要把较多普通怪的累计损耗和奖励、钥匙机会一起算进去。"),
    764: ("给终幕钥匙保留明确的篝火", "满血时治疗价值低，升级可以改善牌组，但延期拿钥匙需要有确实可达的篝火，且不与下一次保命休息撞车。"),
    868: ("无金币支出的升级也要找兑现时机", "神龛强化在随后的战斗才可能表现出来；若升级的是启动牌，检查能否更早打出与是否改变同回合出牌。"),
    869: ("费用下降要看余下的手牌能否利用", "零费破灭留出能量，也会打出并消耗抽牌堆顶；怒火中烧提供力量。先看消耗的收益和耗掉核心牌的风险，再看这回合能否打出额外攻击。"),
    886: ("进店先检查预算和实际成交", "当前仅 5 金币，浏览动作与成交要分开记。若有负担得起的药水、折扣或删牌，进店的价值会随预算而变。"),
    940: ("给终局计划留足抽到关键牌的机会", "跳过延续当前套牌，全身撞击把当前格挡转成伤害。只有经常在需要输出的回合先堆出格挡，才容易抵消多抽到一张条件牌的代价。"),
    1229: ("满血篝火看升级能否赶上硬战", "当前满血，休息的直接治疗空间为零；升级价值取决于在下一场关键战斗能否及时抽到和打出。"),
    1230: ("即时力量要找敌人攻击的回合", "观察弱点需要敌人准备攻击，燃烧提供固定力量并占用能力牌的启动费用。优先考虑敌人行动结构、手上攻击频率和启动回合承压。"),
    1235: ("终战前比较临时技能与可多次抽到的工具", "技能药水即时生成零费技能，燃烧契约要先入手且需要消耗对象，之后才能改善循环。药位已满或关键回合很晚时，比较方式也会变。"),
}


def _action_evidence(description, action):
    evidence = description["evidence"]
    return next(option for option in [evidence["action"], *evidence["alternatives"]]
                if option["id"] == action)


def _changes(level):
    """Floor snapshots are first sightings, including mid-room actions at the root."""
    return {field: [a - b for a, b in zip(level["a"][field], level["b"][field], strict=True)]
            for field in FIELDS}


def _end(pair, side):
    branch = pair[side]
    end = branch["end"]
    entry = next((row for row in branch["resources"]
                  if end and (row["act"], row["floor"]) == (end["act"], end["floor"])), None)
    return {
        "stop": branch["stop"], "cut": branch["cut"], "won": branch["won"],
        "first_on_end_floor": entry, "end": end,
        "steps": branch["steps"],
        "floor_hp_net": end["hp"] - entry["hp"] if entry else None,
    }


def _same_floor(a, b):
    return bool(a["end"] and b["end"] and
                (a["end"]["act"], a["end"]["floor"]) == (b["end"]["act"], b["end"]["floor"]))


def _sample_text(pairs):
    endpoints = [pair["hp_difference"] for pair in pairs if pair["hp_difference"] is not None]
    distinct = {
        (pair["a"]["end"]["floor"], pair["b"]["end"]["floor"])
        for pair in pairs if pair["a"]["end"] and pair["b"]["end"]
        and not _same_floor(pair["a"], pair["b"])
    }
    route = "".join(f"有配对分别在第 {a} 层和第 {b} 层结束。"
                    for a, b in sorted(distinct))
    from collections import Counter
    reasons = Counter(p["reason"] for p in pairs if p["reason"])
    route += "".join(f"{reason}，排除 {count} 对。" for reason,count in reasons.items())
    if not endpoints:
        return route + "没有可比较战后生命的样本。"
    endings = "、".join(f"{value:+d}" if value else "0" for value in endpoints)
    return f"{len(endpoints)}/{len(pairs)} 对通过路径、敌阵与出口核对，战后生命差（实走减替代）逐对为 {endings}。" + route


def _resource_text(floors, n):
    first = next((level for level in floors if level["n"] == n and any(
        any(values) for values in level["difference"].values()
    )), None)
    if first is None:
        if any(level["n"] == n for level in floors):
            return "所有配对都到达的楼层里，首次记录的四项资源相同。"
        return "没有双方全部样本都到达的共同楼层。"
    values = "、".join(f"{FIELDS[field]} {'/'.join(f'{v:+d}' for v in differences)}"
                     for field, differences in first["difference"].items() if any(differences))
    return f"第 {first['act']} 幕第 {first['floor']} 层首次记录时，逐对差为 {values}。"


def _path_text(a, b):
    paths = [action.get("option", {}).get("path") for action in (a, b)]
    if not all(paths):
        return ""
    parts = []
    for path in paths:
        rest = path["next_rest_min"]
        timing = f"最近后续篝火 {rest} 步" if rest > 0 else "无后续篝火"
        low, high = path["end_elite_min"], path["end_elite_max"]
        elites = str(low) if low == high else f"{low} 至 {high}"
        parts.append(f"精英 {elites} 个、{timing}")
    return f"地图可达范围含目的地，实走为{parts[0]}，替代为{parts[1]}。"


def _case(result, description, editorial, audit):
    a, b = (_action_evidence(description, result["action_" + side]) for side in "ab")
    pairs = []
    for world, record in zip(result["pairs"], audit["pairs"], strict=True):
        if world["seed"] != record["world"] or not audit["strict"]:
            raise ValueError("Strategic world mismatch")
        left, right = (_end(world, side) for side in "ab")
        pairs.append({"seed": world["seed"], "a": left, "b": right,
                      "hp_difference": record.get("hp"), "reason": record["reason"]})
    floors = [dict(level, difference=_changes(level)) for level in result["summary"]["resources"]]
    title, explanation = editorial or ("比较首场战斗和资源交换", description["reason"])
    text = (f"实走「{a['label']}」，替代「{b['label']}」。{explanation}"
            f"{_path_text(a, b)}{_resource_text(floors, len(pairs))}{_sample_text(pairs)}")
    caution = ("推演跟随同一策略直到各自首场战斗结束。同层也可能遇到不同敌人、消耗不同药水或改变后续决策。"
               "楼层值是首次快照，战后生命可含治疗；样本用于检查条件，不能据此估计整局胜率。")
    evidence = {"kind": result["kind"], "action_a": a, "action_b": b,
                "observed_effect": description["evidence"]["after"], "floors": floors, "pairs": pairs}
    return dict(title=title, text=text, caution=caution, evidence=evidence)


def build(trace, report, audits=None):
    trace_sha = batch.digest(batch.encode(trace))
    if report["trace_sha256"] != trace_sha:
        raise ValueError("Trace hash mismatch")
    contents = {key: value for key, value in report.items() if key != "checksum"}
    if report["checksum"] != batch.digest(batch.encode(contents)):
        raise ValueError("Report checksum mismatch")
    if audits is None:
        audits = alignment.generate(trace, report)
    editorial = LESSONS if trace_sha == BUNDLED_TRACE else {}
    rows = {}
    for result in report["longer"]["results"]:
        index = result["index"]
        node = trace["nodes"][index]
        row = report["rows"][index]
        if (index != node["index"] or index != row["index"] or
                result["kind"] != node["kind"] or result["action_a"] != node["chosen"]):
            raise ValueError(f"Strategic branch mismatch at {index}")
        rows[str(index)] = _case(result, row["description"], editorial.get(index), audits[str(index)])
    return {"trace_sha256": trace_sha, "report_checksum": report["checksum"],
            "extended": audits, "rows": rows}


def archived(report):
    data = json.loads((HERE / "horizon.json").read_bytes())
    if (data.pop("checksum") != batch.digest(batch.encode(data)) or
            data["report_checksum"] != report["checksum"]):
        raise ValueError("Different strategic lessons")
    for entry in report["longer"]["results"]:
        saved = data["extended"][str(entry["index"])]
        if not saved:
            raise ValueError("Missing strategic evidence")
        alignment.check(entry, saved=saved)
    return data


def attach_holdout(output, trace, report):
    """Repeat selected bundled decisions in disjoint worlds with the same replay policy."""
    from . import timeline

    if output["trace_sha256"] != BUNDLED_TRACE:
        raise ValueError("The holdout steps are defined for the bundled trace")
    runtime = timeline.runtime()[0]
    if trace["runtime"] != runtime.versions or trace["config"] != timeline.CONFIG:
        raise ValueError("Configuration or runtime mismatch")
    from sts_bridge.winif import world_seeds

    for result in report["longer"]["results"]:
        index = result["index"]
        if index not in HOLDOUT_STEPS:
            continue
        seeds = world_seeds(HOLDOUT_BASE, index, 3)
        if set(map(str, seeds)).intersection(result["seeds"]):
            raise ValueError(f"Holdout seeds overlap at step {index}")
        root = timeline.replay(index, trace)
        worlds = [timeline._world(root, seed, result["action_a"], result["action_b"],
                                  True, timeline.SHORT_STEPS) for seed in seeds]
        comparison = dict(result, pairs=worlds, summary=timeline._summary(worlds, True))
        evidence = _case(comparison, report["rows"][index]["description"], None,
                         alignment.check(comparison, root))["evidence"]
        row = output["rows"][str(index)]
        row["evidence"]["holdout"] = {"sampling_seed": HOLDOUT_BASE, "pairs": evidence["pairs"],
                                     "floors": evidence["floors"]}
        row["text"] += "独立重采样复核。" + _sample_text(evidence["pairs"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trace", type=Path, default=HERE / "timeline.json")
    parser.add_argument("--report", type=Path, default=HERE / "coach.json.gz")
    parser.add_argument("--output", type=Path, default=HERE / "horizon.json")
    parser.add_argument("--holdout", action="store_true", help="replay five bundled decisions in disjoint worlds")
    args = parser.parse_args()
    trace = json.loads(args.trace.read_bytes())
    report = json.loads(gzip.decompress(args.report.read_bytes()))
    output = build(trace, report)
    if args.holdout:
        attach_holdout(output, trace, report)
    output["checksum"] = batch.digest(batch.encode(output))
    batch.atomic(args.output, batch.encode(output))
    print(f"{len(output['rows'])} strategic lessons")


if __name__ == "__main__":
    main()
