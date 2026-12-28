"""Render one local Steam observation journal without loading the game or model."""

import argparse
from collections import Counter
import re
from html import escape
import json
from pathlib import Path

from .journal import FORMAT, SOURCES

SCREENS = {
    "MAP": "地图", "COMBAT": "战斗", "CAMPFIRE": "篝火", "REST": "篝火",
    "CARD_REWARD": "选牌奖励", "COMBAT_REWARD": "战斗奖励", "SHOP": "商店",
    "EVENT": "事件", "GRID": "卡牌选择", "BOSS_REWARD": "首领奖励", "CHEST": "宝箱",
}
OUTCOMES = {"VICTORY": "胜利", "DEATH": "死亡"}


def read_journal(path):
    raw = Path(path).read_bytes()
    lines = raw.splitlines()
    warnings = []
    if raw and not raw.endswith(b"\n"):
        lines.pop()
        warnings.append("末行未完整写入，已略过。")
    events = []
    for number, line in enumerate(lines, 1):
        record = json.loads(line)
        if not isinstance(record, dict) or record.get("seq") != number:
            raise ValueError(f"记录序号无效，第 {number} 行")
        events.append(record)
    if not events or events[0].get("event") != "run" or events[0].get("format") != FORMAT:
        raise ValueError("缺少有效的 Steam 建议日志头")
    if events[0].get("source_kind") not in SOURCES:
        raise ValueError("日志来源标签无效")
    linked=set()
    for event in events:
        ref=event.get('decision_seq')
        if event.get('event')=='action' and ref is not None:
            if (type(ref) is not int or not 0<ref<event['seq'] or ref in linked
                    or events[ref-1].get('event')!='decision'):
                raise ValueError("推定操作未指向唯一的前序决策")
            linked.add(ref)
    return events, warnings


def _e(value):
    return escape(str(value if value is not None else "缺失"), quote=True)


def _action(record):
    return _e(record.get("label") or record.get("input") or record.get("action"))


def _percent(value):
    return f"{100 * value:.2f}%" if type(value) in (int, float) and 0 <= value <= 1 else "缺失"


def _inference_note(row):
    if row.get("ambiguity"):
        choices = "、".join(map(_e, row["ambiguity"]))
        return f"。推定存在多解，候选 {choices}，一致性未知"
    if row.get("merged"):
        position = row.get("merged_position")
        ordinal = f"中的第 {position + 1} 步" if type(position) is int else ""
        return f"。合并上报{ordinal}，一致性未知"
    return ""


def _deck_changes(first, last):
    if first is None or last is None:
        return "牌组记录缺失"

    def counts(deck):
        return Counter((card.get("name") or card.get("id") or "未知卡牌", card.get("upgrades", 0)) for card in deck)

    def labels(counter):
        return "、".join(f"{_e(name)}{'+' + _e(upgrades) if upgrades else ''} ×{n}"
                        for (name, upgrades), n in counter.items()) or "无"

    before, after = counts(first), counts(last)
    return f"新增 {labels(after - before)}，移除 {labels(before - after)}"


def _resources(decisions):
    acts = {}
    for row in decisions:
        acts.setdefault(row["visible"].get("act"), []).append(row["visible"])
    lines = []
    for act, states in acts.items():
        first, last = states[0], states[-1]
        hp = [row["current_hp"] for row in states if type(row.get("current_hp")) is int]
        minimum = min(hp) if hp else None
        lines.append(f"<li>第 {_e(act)} 幕，观察楼层 {_e(first.get('floor'))}–{_e(last.get('floor'))}，"
                     f"血量 {_e(first.get('current_hp'))} → {_e(last.get('current_hp'))}，观察最低 {_e(minimum)}。"
                     f"主牌组{_deck_changes(first.get('deck'), last.get('deck'))}。</li>")
    return "<ul>" + "".join(lines) + "</ul>" if lines else "<p>缺少可见资源记录。</p>"


def teaching(row,action):
    """Rules and tradeoffs from the pre-decision wire, independent of the recorded outcome."""
    from .decisions import CARD_RULES
    s=row['visible']
    lines=[]
    paired=(action or {}).get('paired')
    cues=paired.get('rows') if isinstance(paired,dict) else row.get('explanation')
    if isinstance(paired,dict):
        options=paired.get('options')
        if isinstance(options,list) and len(options)==2 and all(isinstance(o,dict) for o in options):
            lines.append(f"当时模拟的首选「{options[0].get('name')}」与备选「{options[1].get('name')}」。")
    if isinstance(cues,list):
        parts=[f'{v[0]} · {v[1]}' for v in cues[:4] if isinstance(v,list) and len(v)==2
               and v[0] in ('依据','取舍','对比','试算') and isinstance(v[1],str)]
        if parts:
            lines.append('当时的面板解释（含可展开项）　'+'。'.join(parts)+'。')
    rec=next((o for o in row['options'] if o['action']==row['top']),None)
    combat=s.get('combat')
    if combat:
        player=combat.get('player',{})
        monsters=[m for m in combat.get('monsters') or [] if not m.get('is_gone')]
        lines.append(f"第 {combat.get('turn','?')} 回合，能量 {player.get('energy','?')}，格挡 {player.get('block','?')}。")
        if not monsters or any(m.get('intent') in (None,'NONE','UNKNOWN','HIDDEN') for m in monsters):
            lines.append("敌方意图信息不全，不能按零伤害安排出牌。")
        else:
            for m in monsters:
                if str(m['intent']).startswith('ATTACK'):
                    amount,hits=m.get('move_adjusted_damage'),m.get('move_hits')
                    if type(amount) is int and amount>=0 and type(hits) is int and hits>0:
                        lines.append(f"{m.get('name') or '敌人'}显示攻击 {amount} × {hits}，后续虚弱、击杀或格挡可以改变结算。")
        hand=combat.get('hand') or []
        seen=set()
        for tag,move in [('建议',rec),('推定操作',action)]:
            if not move or move.get('merged') or move.get('ambiguity'):
                continue
            match=re.fullmatch(r'play (\d+) t(?:n|\d+)',str(move.get('input')))
            if match and int(match[1])<len(hand):
                card=hand[int(match[1])]
                code=card.get('id')
                if code in CARD_RULES and code not in seen:
                    lines.append(f"{tag}的{card.get('name') or code}可以{CARD_RULES[code]}。")
                    seen.add(code)
        if 'Bash' in seen and any(c.get('id')=='Strike_R' for c in hand):
            lines.append("若能量允许连续攻击同一目标，先施加易伤能让后续打击受益。遇到即将到来的攻击，还要检查是否值得留能量防御。")
    elif row['kind']=='CAMPFIRE' and all(type(s.get(v)) is int for v in ('max_hp','current_hp')):
        lines.append(f"距满血差 {s['max_hp']-s['current_hp']} 点，休息的实际回血受上限约束。把这次能补的血与下一战前的升级机会放在一起比较。")
    elif s.get('map_choices'):
        lines.append(f"当前有 {len(s['map_choices'])} 个可见后继节点。先找必须经过的战斗，再看有没有休整和消费的机会。")
    elif s.get('shop') and type(s.get('gold')) is int:
        shop=s['shop']
        prices=[c['price'] for k in ('cards','potions','relics') for c in shop.get(k) or []
                if type(c.get('price')) is int and c['price']>0]
        lines.append(f"记录有 {len(prices)} 项正价商品，其中 {sum(p<=s['gold'] for p in prices)} 项在当前预算内。药水空位、删牌费和折扣还需另查。")
    elif row['kind']=='CARD_REWARD' and s.get('deck'):
        lines.append(f"牌组已有 {len(s['deck'])} 张。拿新牌会影响下一轮抽到关键牌的时机，先看它能否解决最近的战斗压力。")
    if not paired and rec and type(rec.get('p')) in (int,float):
        other=[o for o in row['options'] if o['action']!=rec['action'] and type(o.get('p')) in (int,float)]
        if other and not row.get('free_kill'):
            alt=max(other,key=lambda o:o['p'])
            lines.append(f"已显示的备选中，{alt.get('label') or alt.get('input')} 权重最高，建议与它相差 {(rec['p']-alt['p'])*100:+.1f} 个百分点。这个差值只描述当前策略偏好。")
    return _e(''.join(lines)) if lines else '当前记录不足以核对更多机制，请结合可见选项与资源判断。'


def _decision(row, action):
    state = row["visible"]
    screen = SCREENS.get(row["kind"], row["kind"])
    floor = _e(state.get("floor"))
    top = next((option for option in row["options"] if option["action"] == row["top"]), None)
    preferred = _action(top) if top else "建议缺失"
    if row["free_kill"]:
        preferred += "（斩杀规则覆盖）"
    if action is None:
        played = "未收到关联的推定操作"
    else:
        note = _inference_note(action)
        label = {True: "与建议一致", False: "与建议分歧", None: "缺少可比较建议"}[action["agrees"]]
        played = f"{_action(action)}{note}" if note else f"{_action(action)}（{label}）"
    estimates = {(value["action"], value["input"]): value for value in (action or {}).get("estimates", [])}
    options = []
    for option in row["options"]:
        estimate = estimates.get((option["action"], option["input"]), {})
        win = _percent(estimate.get("win"))
        if win != "缺失":
            win += f"（{_e(estimate.get('win_n'))} 个样本）"
        detail = f" · {_e(option['detail'])}" if "detail" in option else ""
        options.append(f"<li>{_action(option)} · 策略权重 {_percent(option.get('p'))} · "
                       f"条件胜率估值 {win}{detail}</li>")
    estimate_status = {"pending": "推定输入回调时仍在等待", "missing": "推定输入回调时无估值",
                       "reported": "推定输入回调时已收到部分或全部选项的估值"}
    timing = estimate_status.get((action or {}).get("estimates_state"), "缺少关联操作，估值未采集")
    payload = _e(json.dumps(state, ensure_ascii=False, indent=2))
    candidates = _e(json.dumps(row.get("candidates", []), ensure_ascii=False, indent=2))
    heading = f"{row['seq']} · 第 {floor} 层 · {_e(screen)}"
    return (f"<details id='event-{row['seq']}'><summary>{heading} · 建议 {preferred} · 操作 {played}</summary>"
            f"<p>上游决策序号 {_e(row.get('decision'))}。血量 {_e(state.get('current_hp'))} / "
            f"{_e(state.get('max_hp'))}，金币 {_e(state.get('gold'))}。</p>"
            f"<p>{teaching(row,action)}</p><p>{timing}。</p><ul>{''.join(options)}</ul>"
            f"<details><summary>行动前可见信息</summary><pre>{payload}</pre></details>"
            f"<details><summary>模型候选输入</summary><pre>{candidates}</pre></details></details>")


def _timeline(events, matches):
    rows = []
    labels = {"tracking_lost": "影子状态失去同步",
              "tracking_recovered": "影子状态恢复同步"}
    for row in events:
        event = row["event"]
        number = row["seq"]
        if event == "decision":
            rows.append(_decision(row, matches.get(number)))
        elif event == "action" and row.get("decision_seq") is None:
            rows.append(f"<p>记录 {number} · 推定操作 {_action(row)} · 缺少对应建议{_inference_note(row)}</p>")
        elif event == "segment":
            initial_floor = row.get("initial_floor")
            suffix = f" · 初次观察第 {_e(initial_floor)} 层" if initial_floor is not None else ""
            rows.append(f"<p>记录 {number} · 开始观察{suffix}</p>")
        elif event in labels:
            rows.append(f"<p>记录 {number} · {labels[event]}</p>")
    return "".join(rows)


def _reading_list(decisions,matches):
    """Show at most one unambiguous disagreement per floor, never rank by outcome."""
    candidates=[]
    for row in decisions:
        a=matches.get(row['seq'])
        if not a or a.get('agrees') is not False or a.get('merged') or a.get('ambiguity'):
            continue
        suggestions=[o for o in row['options'] if o['action']==row['top']]
        inferred=[o for o in row['options'] if (o['action'],o['input'])==(a.get('action'),a.get('input'))]
        if len(suggestions)!=1 or len(inferred)!=1 or inferred[0]==suggestions[0]:
            continue
        state=row['visible']
        key=(state.get('act'),state.get('floor'))
        if not all(type(i) is int for i in key):
            continue
        candidates.append((not bool(a.get('branch_digest')),row['seq'],key,row,suggestions[0],inferred[0]))
    seen=set()
    result=[]
    for _,seq,key,row,top,played in sorted(candidates):
        if key in seen:
            continue
        seen.add(key)
        resource=row['visible']
        result.append(f"<li><a href='#event-{seq}'>第 {key[0]} 幕 {key[1]} 层 · 记录 {seq}</a>"
                      f" · {_e(resource.get('current_hp'))} 血，{_e(resource.get('gold'))} 金币。"
                      f"建议 {_action(top)}，推定选择 {_action(played)}。"
                      f"<p>{teaching(row,matches[seq])}</p></li>")
        if len(result)==4:
            break
    if not result:
        return '<p>没有同时核对两个候选输入的明确分歧。仍可展开下方记录查看缺失信息。</p>'
    return ('<p>每层选一条，最多四条，优先有分支快照标记的记录。只列候选动作与输入均可核对的分歧。'
            '先比较当时的资源和目标，再展开记录。入选不代表失误或已完成反事实推演。</p><ol>'
            +''.join(result)+'</ol>')


def render(events, warnings=()):
    is_fixture = events[0]["source_kind"] == "steam-protocol-fixture"
    source = "协议测试替身" if is_fixture else "Steam 实机 worker（来源为采集端声明）"
    decisions = [row for row in events if row["event"] == "decision"]
    actions = [row for row in events if row["event"] == "action"]
    matches = {row["decision_seq"]: row for row in actions if row.get("decision_seq") is not None}
    disagreements = [row for row in actions
                     if row.get("decision_seq") is not None and row.get("agrees") is False
                     and not (row.get("ambiguity") or row.get("merged"))]
    orphaned = [row for row in actions if row.get("decision_seq") is None]
    missing = sum(row["seq"] not in matches for row in decisions)
    segments = sum(row["event"] == "segment" for row in events)
    lost = sum(row["event"] == "tracking_lost" for row in events)
    recovered = sum(row["event"] == "tracking_recovered" for row in events)
    ambiguous = sum(bool(row.get("ambiguity")) for row in actions)
    merged = sum(bool(row.get("merged")) for row in actions)
    ending = OUTCOMES.get(events[-1].get("outcome"), "缺少已确认终局")
    warning_html = "".join(f"<p>{_e(warning)}</p>" for warning in warnings)
    links = "、".join(f"<a href='#event-{_e(row['decision_seq'])}'>记录 {_e(row['decision_seq'])}</a>"
                     for row in disagreements) or "无"
    rows = _timeline(events, matches)
    return f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>尖塔建议复盘</title>
<style>
body{{font:16px/1.6 system-ui,sans-serif;max-width:1000px;margin:2rem auto;padding:0 1rem;color:#202526;background:#faf8f2}}
details{{padding:.5rem .8rem;margin-bottom:.5rem;border:1px solid #dedbd0;border-radius:.35rem;background:#fff}}
summary{{cursor:pointer}} pre{{white-space:pre-wrap;overflow-wrap:anywhere}} a{{color:#1e5279}}
</style>
<main>
<h1>尖塔建议复盘</h1>
<p>来源：{source}。结果：{ending}。</p>
{warning_html}
<p>观察区段 {segments}，决策画面 {len(decisions)}，推定操作 {len(actions)}，分歧 {len(disagreements)}，
无关联操作的画面 {missing}，无关联建议的操作 {len(orphaned)}，多解操作 {ambiguous}，
合并上报的操作 {merged}，
失同步 {lost} 次、恢复 {recovered} 次。</p>
<p>操作由后续协议状态推定，并可能出现多解或合并上报。日志覆盖顾问观察期间的回调。
策略权重反映策略的行动偏好。条件胜率估值依赖模型和采样，采集时点为推定操作回调，
无法证明玩家点击前已看到该数值。单局胜负无法验证另一选项的结果。</p>
<h2>分幕可见资源</h2>
<p>资源变化取每幕首尾观察。两次观察之间可能发生多项变化，牌组升级表现为旧版本移除和新版本新增。</p>
{_resources(decisions)}
<h2>建议与操作分歧</h2>
{_reading_list(decisions,matches)}
<p>{links}</p>
<h2>逐决策记录</h2>
{rows}
</main></html>
"""


def main():
    parser = argparse.ArgumentParser(description="从 Steam 建议日志生成可双击打开的中文复盘 HTML。")
    parser.add_argument("journal", type=Path)
    parser.add_argument("html", type=Path, nargs="?")
    args = parser.parse_args()
    output = args.html or args.journal.with_suffix(".html")
    if output.suffix.casefold() != ".html":
        parser.error("输出必须使用 .html 扩展名。")
    try:
        events, warnings = read_journal(args.journal)
        html = render(events, warnings)
        with output.open("x", encoding="utf-8") as stream:
            stream.write(html)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"复盘生成失败：{error}\n")
    print(output)


if __name__ == "__main__":
    main()
