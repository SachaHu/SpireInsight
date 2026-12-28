"""Compare route packages at map decisions. Never pool seeds or select only survivors."""
import json
from .route_trial import OUT, compare


def group(label,pairs,act,target,moves):
    rows=[]
    for p in pairs:
        a,b=p['elite'],p['rest']
        if [a['actions'][0],b['actions'][0]]!=moves or a['start']!=b['start'] or a['start']['hp']!=43:
            raise ValueError('Route assignment mismatch')
        match=compare(a,b,act,target)
        nodes=[x['path'][-1]['node'] for x in (a,b)]
        same=match['route_delta'] is not None and len(nodes[0])==1 and nodes[0]==nodes[1]
        def status(side):
            end=side['end']
            return (f"{end['act']}幕{end['floor']}层 {end['kind']}" if end else
                    {'DEATH':'死亡','limit':'步数截断','engine_truncated':'引擎截断',
                     'missed_boundary':'错过边界'}.get(side['stop'],side['stop']))
        health=[f"{r['end']['hp']}/{r['end']['max_hp']}" if r['end'] else '—' for r in (a,b)]
        rows.append(dict(same_node=same,stops=[status(a),status(b)],health=health,**match))
    return dict(label=label,act=act,target=target,rows=rows)


def attach(note,runtime,risk=True):
    raw=json.loads(OUT.read_bytes())
    spec=raw['spec']
    if spec['runtime']!=runtime:
        raise ValueError('Trial runtime mismatch')
    groups=[]
    for fire in (True,False):
        pairs=[raw['pairs'][f'{fire}/{w}'] for w in spec['worlds']]
        groups.append(group('#314 '+('两瓶药' if fire else '移除火焰药水'),pairs,2,26,[208,207]))
    for seed,act,target in [(7251,2,26),(7253,1,9)]:
        pairs=[json.loads(OUT.with_name(f'pilot_{seed}{suffix}.json').read_bytes()) for suffix in ('','_2','_3')]
        if (len({p['world'] for p in pairs})!=3 or len({p['source'] for p in pairs})!=1 or
                any((p['seed'],p['target'],p['runtime'])!=(seed,target,runtime) for p in pairs)):
            raise ValueError('Inconsistent route samples')
        raw[str(seed)]=pairs
        groups.append(group(f'留出 {seed}',pairs,act,target,[207,208]))
    if [[r['route_delta'][0] if r['route_delta'] else None for r in g['rows']] for g in groups]!=[
            [24,4,7],[17,-12,7],[32,-16,-7],[4,15,-17]]:
        raise ValueError('Review route examples after data change')
    if risk:
        raw['risk']=json.loads(OUT.with_name('route_risk.json').read_bytes())
        ids=spec['worlds']*2+[p['world'] for s in ('7251','7253') for p in raw[s]]
        for r,w,v in zip((r for g in groups for r in g['rows']),ids,raw['risk'],strict=True):
            if w!=v['world']:
                raise ValueError('Risk world changed')
            r['lowest']=[v['elite'][2],v['rest'][2]]
    note['evidence']['routes']=raw
    note['routes']=groups
    note['route_lesson']=(
        '43 血时，两瓶药都在的三对里，先战到第 26 层均多留血。移除火焰药水后，第二对先战剩 56 血，先整备剩 68 血，先战多一件遗物。另两对仍是先战多留血。'
        '两局留出带的是能力药水和火焰药水。7251 第一对两边都遇到扎人的书，一边随后打怪，一边逛商店。7253 第三对先战一路打了两场精英，另一边去了两次篝火。先战多两件遗物，却多用两瓶药，剩 25 血对 42 血。下一场硬仗前还有机会回血吗？新增遗物能立刻帮你少挨打吗？'
        '7253 第一对更容易误判。先战终点多 4 血，途中最低却只有 11 血，先去篝火最低 32 血。若你担心下一击，先看能否撑到休整，再谈终点收益。'
        '所有起点都改为 43 血。每组三个隐藏世界，原局两组复用相同世界。两条路的房间、遇敌楼层和后续选择不同，留出局连终点位置也不同。只能比较整条路线的资源，无法隔离药水或某场战斗的贡献。'
        '没有观察到死亡或截断，不能据此推断安全或胜率。用药只计主动使用，遗物按净增件数计，未衡量强度。')
