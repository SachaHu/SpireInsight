"""Evidence-bounded teaching. Optional local model selects a lesson outline only."""
import json
import os
import subprocess
from .lab import scan

LABEL = {207:'休息', 208:'升级', 209:'回忆'}


def catalogue(rows, control, hp, card):
    p, baseline = rows[hp-1], control[hp-1]
    edges = [(a,b) for a,b in zip(rows,rows[1:]) if a[1]!=b[1]]
    delta = (p[3]-baseline[3])*100
    scope = dict(seed=42, hp=hp, card=card, model='pi3c10',
                 fields=['hp','preferred','rest','smith','recall'])
    def fact(name, text, **evidence):
        return dict(id=name,text=text,evidence={**scope,**evidence})
    return [
        fact('preference', f'观察 · 本局 {hp} 血时，首选{LABEL[p[1]]}，策略偏好为 {p[p[1]-205]:.2%}。', point=p),
        fact('threshold', '边界 · '+('，'.join(
            f'{a[0]} 到 {b[0]} 血从{LABEL[a[1]]}变为{LABEL[b[1]]}' for a,b in edges)
            or '本次扫描没有翻转')+'。', pairs=edges,scan=rows),
        fact('control', f'对照 · 同血量下，升级偏好相对原牌组变化 {delta:+.2f} 个百分点。'
             if card is not None else '对照 · 保持牌组不变，仅调节生命值。', edited=p,control=baseline),
        fact('hypothesis', '假设 · 血量较低时，立即回血可能更有吸引力。可在相同世界强制选择升级，比较下一战的血量损失。', point=p),
        fact('limits', '证据边界 · 此处只测量一个篝火的策略偏好。没有估计击心率，也没有测量终局胜负。', measured='policy_only')
    ]


def validate(order, facts):
    """Free text, substitutions, invented sources and missing caveats fail closed."""
    by_id = {f['id']:f for f in facts}
    if (type(order) is not list or not all(type(x) is str for x in order)
            or sorted(order)!=sorted(by_id) or order[-1]!='limits'):
        raise ValueError('解释引用不完整或存在未验证内容')
    return [by_id[key] for key in order]


def explain(hp, card=None, topic='threshold'):
    if type(hp) is not int or not 1 <= hp <= 75 or topic not in ('threshold','control','preference'):
        raise ValueError('请检查问题和血量')
    rows = next(iter(scan(card)['curves'].values()))
    control = scan()['curves']['base'] if card is not None else rows
    facts = catalogue(rows,control,hp,card)
    order = [topic]+[f['id'] for f in facts if f['id']!=topic]
    mode = 'offline'
    command = os.getenv('SPIRE_LESSON_COMMAND')
    if command:
        argv = json.loads(command)
        if not isinstance(argv,list) or not argv or not all(isinstance(x,str) for x in argv):
            raise ValueError('讲解命令应为 JSON 参数数组')
        prompt = dict(topic=topic, facts=facts, instruction='仅返回全部事实 ID 排序的 JSON 数组，limits 放在最后。')
        result = subprocess.run(argv,input=json.dumps(prompt,ensure_ascii=False),encoding='utf8',
                                capture_output=True,timeout=30,check=True)
        order = json.loads(result.stdout)
        mode = 'local_outline'
    return dict(mode=mode,statements=validate(order,facts))

def recheck(seed, hp, variant):
    """Rebuild the study node and rerun all available controls at the requested HP."""
    from . import study
    from .lab import read, HERE
    data = read(HERE/'study.json')
    case = next((c for g in data['cohorts'].values() for c in g['cases'] if c['seed']==seed), None)
    if case is None or variant not in case['variants'] or type(hp) is not int or not 1<=hp<=case['max_hp']:
        raise ValueError('无效的研究条件')
    study.load_runtime()
    env = study.replay_case(case)
    rows = {}
    for name, sweep in case['variants'].items():
        t = study.edit(env,name,case['defend_index'])
        t.set_hp(hp)
        p = study.point(t)
        expected = sweep['points'][hp-1]
        if p[:2]!=expected[:2] or max(abs(p[i]-expected[i]) for i in (2,3))>1e-6:
            raise ValueError(f'{name} 实时值与归档分歧')
        rows[name] = p
    delta = (rows[variant][3]-rows['base'][3])*100
    return dict(seed=seed,hp=hp,variant=variant,points=rows,
                text=f'重算通过。相对同血量原局，升级偏好变化 {delta:+.2f} 个百分点。'
                     +('首选发生翻转。' if rows[variant][1]!=rows['base'][1] else '首选保持不变。')
                     +'这里只核对策略，收益需另看配对推演。')
