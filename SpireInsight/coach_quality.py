"""Offline, development-only Markdown report. Never starts an engine or calls a model."""
import hashlib
import json
from pathlib import Path
from . import coach_eval, coach_methods, game_coach


# Pin the sources for manual findings. A new reply requires a new review.
BASELINES = {
    'tie77_usage': '805d473c3a0add9d29ef583470e29276c8da3d1fb10618d8de74d217755bacca',
    'tie77_plus': '20df2595df0950dfef713ef19dd328cd0cc48de8718f3189b01175157d410f91',
    'coachauto2_usage': 'e0fe6492f0f928eaabc17616e66b14e18684ba4b6d197803fe81f6c88aea950c',
}


def baseline(folder, name):
    path = folder / (name+'.json')
    if not path.is_file():
        return '本机没有这份记录，跳过。'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=BASELINES[name]:
        return '文件已变化，旧复核意见不适用。'
    record = json.loads(raw)
    if name=='coachauto2_usage':
        tip = coach_methods.conclusion(record['tools'])
        return ('#92 只存有工具数据。两对模拟的首战平均生命是升级 67、休息 69。'
                '另一项在同一 73 血预升级一张牌。历史说明记录了样本单位混淆，缺少原文，不做语义打分。'
                '\n\n当前本机给模型的收尾提醒如下。\n\n> '+tip)
    reply, errors = coach_eval.read_record(path)
    issues = errors + coach_eval.reply_issues(reply)
    if issues:
        return '历史格式失败。' + ''.join(issues) + '没有可评正文，不做语义打分。'
    return ('历史实测原文通过格式检查。\n\n> '+reply+
            '\n\n人工复核第 1–3 项未满足。缺少出牌顺序、消除攻击的过程和三条路线共同使用暴走的核对。'
            '旧工具只提供终点，不能要求模型补造过程。第 4 项满足，正文限定了样本和下回合终点。')


def local_checks(folder):
    """Check structured facts first. Neither game-generated prose nor keywords grade a model."""
    pairs = folder/'quality-pairs.json'
    if pairs.is_file():
        rows = json.loads(pairs.read_bytes())
        for case,index,actions,a,b,hp,field,expected in (
            ('steam-trade',9,(8,24),'防御','打击→2号',(80,78),'enemies_alive',(2,1)),
            ('steam-counter',14,(16,30),'打击→1号','痛击→1号',(80,80),'enemy_hp',(5,2)),
            ('steam-exit',11,(2,22),'打击','防御',None,None,None),
        ):
            def match(r):
                if r.get('status')!='comparable' or (r['a']['label'],r['b']['label'])!=(a,b):
                    return False
                if field is None:
                    return (r.get('same_turn_winner')=='a' and r.get('worlds_with_same_turn_win')==2
                            and r.get('horizon')=='combat_exit_vs_next_turn')
                return (r.get('horizon')=='next_turn' and r['worlds_matched']==2 and
                        all(tuple(r['resources'].get(key,{}).get(s) for s in 'ab')==values
                            for key,values in (('hp',hp),(field,expected))))
            hits=[row['result'] for row in rows if row['index']==index and
                  tuple(row['result'][s]['action'] for s in 'ab')==actions]
            if len(hits)!=1 or not match(hits[0]):
                raise ValueError(f'{case} 无匹配证据，请复查重放结果')
            yield case, game_coach.evidence(dict(name='compare_actions',result=hits[0]))
    slime=folder/'m4-slime-offline.json'
    if slime.is_file():
        data=json.loads(slime.read_bytes())
        if data.get('offline') is not True:
            raise ValueError('需要本机离线推演记录')
        tools=[dict(name='compare_actions',result=data['results'][k]) for k in ('9/23','30/9')]
        summary=game_coach._aligned_tie([t['result'] for t in tools])
        paths={9:['打击','暴走','防御'],23:['痛击','暴走'],30:['暴走','痛击']}
        if not summary or any(t['result']['resources']['hp']['a']!=77 for t in tools):
            raise ValueError('三路样本不再匹配')
        for tool in tools:
            for side in 'ab':
                result=tool['result']
                group=result['trace'][side][0]
                if ([s[0] for s in group['steps']]!=paths[result[side]['action']] or
                        group['next_turn']!=dict(block=0,surviving_original_hp={'2':30})):
                    raise ValueError('起手顺序或敌阵已变化')
        yield 'slime-f4', summary
        scan=data['scan']
        points=[(p['block'],p['choice']['action']) for p in scan['points']]
        if points!=[(0,30),(1,24),(2,24),(4,24),(5,24),(6,24)]:
            raise ValueError('格挡扫描与记录不符')
        yield 'slime-block',game_coach.evidence(dict(name='scan_block',result=scan))


def report(folder):
    dev=coach_eval.DEVELOPMENT
    yield '# SpireInsight 解释质量复核'
    yield (f'固定案例共 {len(dev)+len(coach_eval.HOLDOUT)} 个，开发 {len(dev)} 个，'
           f'留出 {len(coach_eval.HOLDOUT)} 个。仅复核开发集。下列数据不构成新版模型通过率。')
    yield '## 历史 DeepSeek Flash 记录'
    for name in BASELINES:
        yield '### '+name.replace('_',' ')
        yield baseline(folder,name)
    yield '## 本机重放证据'
    yield '以下为工具数据生成的摘要，不是模型回复。每项配对沿用同一决策的随机世界，不累计为独立样本。'
    checks=list(local_checks(folder))
    yield f'找到 {len(checks)} / 5 项可用的本地核对结果。缺失的记录不计通过。'
    for key,text in checks:
        yield '### '+dev[key].question
        yield text.replace('\n','  \n')
        yield '人工复核要点 · '+dev[key].boundary
    yield '## 开发集逐项复核表'
    yield '复测时保留原话、真实工具轨迹与终点。逐项记录满足、未满足或证据不足，附对应原句。'
    for name,case in dev.items():
        yield f'### {name} · {case.kind}'
        yield case.question+'  \n候选 · '+' / '.join(case.candidates)
        yield '\n'.join('- '+s for s in case.evidence)
        yield '可考虑的替代 · '+case.alternative+'  \n结论边界 · '+case.boundary
        yield '\n'.join('- [ ] '+s for s in case.review)
        yield '依据 · '+case.source


if __name__=='__main__':
    print('\n\n'.join(report(Path(__file__).resolve().parents[1]/'private')))
