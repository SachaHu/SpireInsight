"""Read timing and carried resources from the saved pick/skip branches."""
from . import draft_study


def timing_summary(study, group):
    counts = {timing: dict(higher=0, equal=0, lower=0) for timing in (
        'turn_one', 'later', 'unrecorded'
    )}
    unmatched = 0
    for case in study['cases']:
        if case['seed'] not in study['seeds'][group]:
            continue
        for pair in case.get('pairs', []):
            differences = draft_study.differences(pair)
            if len(differences) != draft_study.FIGHTS:
                unmatched += 1
                continue
            floor = pair['a']['combats'][-1]['floor']
            turns = [play['turn'] for play in pair['a']['play'] if play['floor'] == floor]
            timing = 'unrecorded' if not turns else 'turn_one' if min(turns) == 1 else 'later'
            gap = differences[-1]
            result = 'higher' if gap > 0 else 'lower' if gap < 0 else 'equal'
            counts[timing][result] += 1
    return dict(timing=counts, unmatched=unmatched)


def example(study, seed, index):
    case = next(case for case in study['cases'] if case['seed'] == seed)
    pair = case['pairs'][index]
    gaps = draft_study.differences(pair)
    if len(gaps) != draft_study.FIGHTS:
        raise ValueError('Expected three matched combats for the selected example')
    pick, skip = (pair[key]['combats'][-1] for key in 'ab')
    floor = pick['floor']
    plays = [play for play in pair['a']['play'] if play['floor'] == floor]
    return dict(seed=seed, world=pair['world'], floor=floor, card=case['card']['id'],
                gaps=gaps, plays=plays, pick=pick, skip=skip)


def add(notes):
    note = notes['15']
    study = note['evidence']['three_combats']
    discovery = timing_summary(study, 'discovery')
    holdout = timing_summary(study, 'holdout')
    shockwave = example(study, 42, 1)
    anger = example(study, 6210, 0)

    def describe(group):
        counts = group['timing']['turn_one']
        return f"{counts['higher']} 对多留血、{counts['equal']} 对持平、{counts['lower']} 对少留血"

    def resources(case, key):
        return '、'.join(
            f"{case[branch]['start'][key]} → {case[branch]['end'][key]}"
            for branch in ('pick', 'skip')
        )

    note['text'] += (
        f"\n拿牌前，先给它找一个具体的出手机会。用震荡波减伤时，问它能否赶上大攻击，"
        f"若这回合只有三点能量，打出后剩的一点能挡什么。用易伤输出时，问后续攻击能否在减益结束前抽到。"
        f"如果当前最缺的是当回合格挡或斩杀，而新牌来得晚或挤占能量，跳过就更值得考虑。"
        f"\n即使首回合出手，也要分清入场差和战中变化。示例第二对在第 {shockwave['floor']} 层首回合打震荡波，"
        f"拿牌、跳过两支从入场到战后的生命分别是 {resources(shockwave, 'hp')}，"
        f"战后差 {shockwave['gaps'][-1]} 血里已有 "
        f"{abs(shockwave['pick']['start']['hp'] - shockwave['skip']['start']['hp'])} 血的入场差。"
        f"同一路径和遭遇的三战样本中，第三战首回合打出所选牌的配对，发现组有 {describe(discovery)}，"
        f"留出组有 {describe(holdout)}。两组分别有 {discovery['unmatched']}、{holdout['unmatched']} 对"
        f"未能核对三战完整路径、遭遇与终点，未计入时点比较。"
        f"\n留出组种子 {anger['seed']} 的愤怒第一战后多 {anger['gaps'][0]} 血，第三战从第 1 回合开始"
        f"在 {len({play['turn'] for play in anger['plays']})} 个回合里打出，"
        f"战后却少 {abs(anger['gaps'][-1])} 血。两支第三战入场到战后的生命为 {resources(anger, 'hp')}，"
        f"药水瓶数为 {resources(anger, 'potions')}。"
        f"换一局时，先指出你希望这张牌解决哪一回合的攻击或防御，再用同场战斗的入场资源、"
        f"出手时点和战后资源检验判断。新牌跟不上关键回合，或收益要靠额外药水才能兑现时，重新比较跳过。"
    )
    note['caution'] += (
        '出牌时点是拿牌分支的事后观察。日志按牌名记录，无法逐张辨认后续获得的同名牌，'
        '也无法从出牌记录断言何时抽到或实际省了多少伤害。双方的抽牌、行动和入场资源都可能不同，'
        '这组配对只能比较两条完整分支。每个种子的多个世界共享起点。'
    )
    note['evidence']['draft_links'] = dict(
        discovery=discovery, holdout=holdout, shockwave=shockwave, anger=anger,
    )
