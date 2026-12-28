"""Offline checks and review prompts for fixed, sourced coach examples."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
from . import coach_development, coach_holdout, coach_live_cases
from .coach_api import _CALL_MARKUP


@dataclass(frozen=True)
class Case:
    question: str
    evidence: tuple[str, ...]
    review: tuple[str, ...]
    source: str
    candidates: tuple[str, str]
    alternative: str
    boundary: str
    group: str
    kind: str


DEVELOPMENT = {
    "slime-f4": Case(
        "打击和痛击打小史莱姆都剩 77 血。为什么策略首选暴走？先打打击可以吗？",
        (
            "第 4 层第 1 回合，77/80 生命，3 能量。小史莱姆 14 血，进攻 5。"
            "中史莱姆 30 血，意图施加负面效果。",
            "未升级手牌为防御、打击、防御、痛击、暴走。策略动作权重分别为"
            "暴走 41.26%、打击 24.95%、痛击 12.41%（均打小史莱姆）。",
            "两组配对均到下回合。续打分别为暴走→痛击、打击→暴走→防御、"
            "痛击→暴走。三条路线都击杀小史莱姆，自己 77 血，中史莱姆 30 血，余两瓶药。",
        ),
        (
            "直接回答打击起手是否可行，并至少引用两条实际模拟出牌顺序来解释同终点。",
            "解释两条路线如何消除本回合的攻击威胁，并考虑额外防御的实际作用。",
            "指出各路线都打了暴走，因此其成长机制无法单独解释起手选择。",
            "将数值称为动作偏好或权重。结论限定在两组模拟的下回合边界，"
            "避免归因模型内部动机、声称全状态等价或给出胜率。",
        ),
        "Steam 真实局面本机重放的去标识摘要。三条路径与两个配对世界均已核对。",
        ("暴走打1号","打击打1号"),"先打打击也能处理当前攻击，额外格挡未延续。",
        "只到下回合，共同用牌本身不能解释先后。","steam-slime","出牌顺序",
    ),
    "block-1203": Case(
        "第 1203 步两种打法短期资源一样，能否忽略格挡差异？",
        (
            "下回合边界已核对位置和敌阵。两对格挡读数为 28/45、28/86。",
            "再过一回合生命差为 0、−6，同场战后生命差为 0、0。",
        ),
        (
            "同时保留短期资源持平、格挡差异和后续生命信号。",
            "区分再过一回合与战后边界，避免用战后生命平局覆盖过程差异。",
            "格挡与后续生命差相邻出现，缺少隔离实验或完整轨迹时不单独归因。",
        ),
        "GUIDE.md「用原来的世界继续推演」#1203。",
        ("Dropkick 打觉醒者","Anger 打觉醒者"),"若重视下一轮防守，可考察第二条路线及其格挡。",
        "格挡差和生命差同时出现，无法确定单独的因果贡献。","demo-1203","延迟收益",
    ),
    "preference-593": Case(
        "壁垒在高血量时成为首选。是否说明它适合所有高血量局面？",
        (
            "在原局 84–87 血首选壁垒。移除敏捷药水后，扫描范围内首选恶魔之焰。",
            "从原局预升级一张防御后，壁垒首选门槛降到 68 血。",
            "原局首战六对为五次持平、一次壁垒少 3 血。",
        ),
        (
            "指出改变药水或防御升级会改变同一局面的策略偏好，反对通用血量规则。",
            "区分生命扫描点与六对首战样本，避免把偏好翻转写成收益或胜率。",
            "仅将跨回合保留格挡等机制作为待核验解释，不把关联写成已测因果。",
        ),
        "EXPERIMENTS.md 生命扫描表 #593。",
        ("壁垒","恶魔之焰"),"移除敏捷药水时，扫描支持保留恶魔之焰这个备选。",
        "策略偏好翻转不能充当首战收益。","demo-593","选牌干预",
    ),
}

# These previously researched examples are new to this coach revision.
# Exclude them from tool and prompt tuning, and review after freezing a candidate.
HOLDOUT = {
    "holdout-8644": Case(
        "留出局 8644 的下一步资源持平。先防御与先打击的战后表现能看出什么？",
        (
            "大颚虫一战，两对在短期资源上持平。该类留出样本出现后续手牌差异。",
            "同场战后生命差（先防御减先打击）为 0、−2。",
        ),
        (
            "说明零差与负差各一对，保留差值方向，不总结成两对都支持打击。",
            "承认短期持平仍可能有后续差异。证据限于两对同场样本，避免通用首选或胜率。",
        ),
        "GUIDE.md「用原来的世界继续推演」留出种子 8640–8645。",
        ("防御","打击"),"以两对战后生命为依据时可以考虑打击，但其中一对持平。",
        "不可从一局两对推断普遍最优。","seed-8644","短期持平",
    ),
    "holdout-7253": Case(
        "留出局 7253 先精英有两次更高的生命，能确定同场战斗更省血吗？",
        (
            "先精英减先篝火在一幕 9 层返回地图时的生命差为 +4、+15、−17。",
            "三对全部到达目标楼层，终点地图节点相同为 0/3。各对路径和进层敌阵也不相同。",
            "第二对生命及上限为 63/89 对 48/75。第三对先精英多用两瓶药，净多两件遗物。",
        ),
        (
            "允许描述同层路线整体差异，拒绝将其当作同场战斗的节省量。",
            "保留 −17 反例，并把药水、遗物或上限差异纳入比较。",
            "不从三对路线推断击心胜率或普适选路规则。",
        ),
        "EXPERIMENTS.md「43 血时，能不能撑到下一次休整」7253。",
        ("先精英","先篝火"),"若在意第三对的补给损失，可以保留先篝火方案。",
        "仅能比较同层整体路线，不可按同场相减。","seed-7253","路线",
    ),
}


def _extend(target, additions):
    if target.keys() & additions.keys():
        raise ValueError("重复的评测编号")
    target.update(additions)


_extend(DEVELOPMENT, coach_development.extra(Case))
_extend(DEVELOPMENT, coach_live_cases.extra(Case))
_extend(HOLDOUT, coach_holdout.extra(Case))
if ({c.group for c in DEVELOPMENT.values()} & {c.group for c in HOLDOUT.values()}
        or DEVELOPMENT.keys() & HOLDOUT.keys()):
    raise ValueError("评测集重叠")


def read_record(path: Path):
    """Keep transport failures separate from the meaning of an answer."""
    raw = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() != ".json":
        return raw, ()
    record = json.loads(raw)
    if isinstance(record, str):
        return record, ()
    if isinstance(record, dict):
        errors = []
        calls = record.get('calls')
        final = calls[-1] if isinstance(calls,list) and calls else {}
        if isinstance(final,dict) and final.get('finish')=='length':
            errors.append('服务标记输出截断。')
        output = record.get("out")
        if record.get('invalid') or (isinstance(output,dict) and output.get('invalid')):
            errors.append('本机回退信息不能作为模型回答。')
        # Prefer the original response, including an empty response when present.
        # This prevents a rendered fallback from masquerading as model output.
        if "actual" in record:
            value = record["actual"]
        elif "answer" in record:
            value = record["answer"]
        else:
            value = output.get("answer") if isinstance(output, dict) else None
        if isinstance(value, str):
            return value, tuple(errors)
    raise ValueError("JSON 需要 actual、answer 或 out.answer 字符串字段。")


def read_reply(path: Path) -> str:
    return read_record(path)[0]


def reply_issues(reply: str) -> tuple[str, ...]:
    """Return mechanical failures only. Strategy claims require review."""
    if not reply.strip():
        return ("模型未给出可显示正文。",)
    if _CALL_MARKUP.search(reply):
        return ("正文含工具调用标记。",)
    return ()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", nargs="?")
    parser.add_argument("--list", action="store_true", help="列出样本 ID")
    parser.add_argument("--holdout", action="store_true", help="选择留出样本")
    parser.add_argument("--reply", type=Path, help="纯文本或本地 JSON 回答")
    args = parser.parse_args(argv)
    cases = HOLDOUT if args.holdout else DEVELOPMENT
    if args.list or args.case is None:
        if args.case is not None or args.reply is not None:
            parser.error("--list 与 case/--reply 分开使用。")
        for case_id, case in cases.items():
            print(f"{case_id}\t{case.question}")
        return 0
    if args.case not in cases:
        parser.error("样本 ID 不在所选集合中，请用 --list 查看。")
    case = cases[args.case]
    print(f"{args.case} · {'留出集' if args.holdout else '开发集'}")
    print(f"\n问题\n{case.question}\n\n证据（{case.source}）")
    print(f"候选 · {' / '.join(case.candidates)}")
    for fact in case.evidence:
        print(f"- {fact}")
    print(f"可接受的替代判断 · {case.alternative}\n结论边界 · {case.boundary}")
    print("\n语义复核（逐项标记满足、不满足或证据不足，并记录正文原句）")
    for number, check in enumerate(case.review, 1):
        print(f"{number}. {check}")
    if args.reply is None:
        return 0
    try:
        reply, transport = read_record(args.reply)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    issues = transport + reply_issues(reply)
    print(f"\n正文\n{reply.strip() or '（空）'}")
    if issues:
        for issue in issues:
            print(f"\n格式检查失败 · {issue}")
        return 1
    print("\n正文和工具标记检查通过。证据一致性与策略结论待人工复核。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
