"""Join verified stages, keeping observations, interventions and outcomes distinct."""
import gzip
import json
from pathlib import Path
from . import batch
from . import timeline as t

REPORT = batch.HERE/'coach.json.gz'
SCHEMA = 2


def versions(trace):
    result={s:batch.signature(s,trace) for s in batch.STAGES}
    for name in ('coach','chains','longer','alignment'):
        result[name]=batch.digest((batch.HERE/(name+'.py')).read_bytes().replace(b'\r\n',b'\n'))
    return result


def legacy_versions(trace):
    """Reproduce the exact pre-alignment schema 2 inputs for arbitrary old traces."""
    def source(name):
        return (batch.HERE/(name+'.py')).read_bytes().replace(b'\r\n',b'\n')

    before, _, after=source('timeline').partition(b'    if short:\n        from . import alignment\n')
    original=before.replace(b'    result = dict(index=index, kind=kind, source=SOURCE,',
                            b'    return dict(index=index, kind=kind, source=SOURCE,')
    original+=after.partition(b'    return result\n')[2]
    if batch.digest(original)!='9800bc4dcf50d8785fe55d40b051b57b32e0442086bd3cd812915e5bd383214c':
        return None
    prefix=batch.encode(trace)+source('batch')+original+source('capture')
    return dict({s:batch.digest(prefix+source(s)) for s in batch.STAGES},
                coach='b0900b7ce1c94171a34d03e38ddd073e5900d5d06a24c59f0906bbf27bc0254e',
                chains=batch.digest(source('chains')),
                longer='d471a008382beafa7ac6a16d6ff98e477704675ec84f9b75e32fbcccdfb9ba94')


def summarize_pairs(result):
    pairs = result['pairs']
    if not pairs:
        return '当前只有一个合法操作，无替代动作可比较。' if result['status']=='no_alternative' else '此节点不支持安全重采样。'
    same = [p for p in pairs if p['matched']]
    messages = []
    deaths = [sum(p[side].get('won') is False for p in pairs) for side in ('a','b')]
    wins = [sum(p[side].get('won') is True for p in pairs) for side in ('a','b')]
    cuts = sum(any(p[k]['stop'] in ('step_limit','engine_truncated') for k in ('a','b')) for p in pairs)
    if sum(deaths)+sum(wins):
        messages.append(f'到达终局的样本中，实走分支 {wins[0]} 胜 {deaths[0]} 负，替代分支 {wins[1]} 胜 {deaths[1]} 负。')
    if cuts:
        messages.append(f'{cuts} 对至少一条路线达到步数上限或被引擎截断。')
    if same:
        parts=[]
        enemy_ok=all(p['a']['stop']=='next_turn' and p['a'].get('roster')==p['b'].get('roster') for p in same)
        for field,name in [('hp','生命'),('max_hp','生命上限'),('enemy_hp','敌方总生命'),('potions','药水数'),('gold','金币'),('deck_size','牌组张数')]:
            if field=='enemy_hp' and not enemy_ok:
                continue
            diff = sum(p['a']['end'][field]-p['b']['end'][field] for p in same)/len(same)
            if diff:
                parts.append(f'{name} {diff:+g}')
        text = '实走分支相对替代分支的平均差为'+'、'.join(parts) if parts else '两条路线的玩家生命、上限、药水数、金币和牌组张数均值相同，卡牌与状态仍可能不同'
        messages.append(f'{len(same)}/{len(pairs)} 对到达同层、同回合和同类决策，{text}。')
    if len(same)<len(pairs):
        messages.append('终局、截断或终点不齐的样本不计入资源差。')
    return ''.join(messages)


def select_highlights(trace, attributions, experiments):
    """Surface diverse study candidates, never classify mistakes by preference alone."""
    items=[]
    for n,attr,pair in zip(trace['nodes'],attributions,experiments,strict=True):
        if not n['branchable']:
            continue
        flips = [x for x in attr['tests'] if x['flipped'] and x['comparison']=='same_actions']
        hp = [abs(p['a']['end']['hp']-p['b']['end']['hp']) for p in pair['pairs'] if p['matched']]
        gap = sum(hp)/len(hp) if hp else 0
        outcomes = any(p['a'].get('won')!=p['b'].get('won') for p in pair['pairs'])
        tags = []
        if flips:
            tags.append('引擎干预后首选编号翻转' if any(x['type']=='game_edit' for x in flips) else '输入探针下首选编号翻转')
        if gap>=3:
            tags.append(f'可比 {len(hp)}/{len(pair["pairs"])} 对，生命差绝对值平均 {gap:g}')
        if outcomes:
            tags.append('到达终局的情况不同')
        if n['chosen']!=n['preferred']:
            tags.append('记录与首选不同')
        if tags:
            items.append(dict(index=n['index'],act=n['act'],floor=n['floor'],kind=n['kind'],tags=tags,
                              priority=(bool(flips),outcomes,min(gap,20))))
    ranked=sorted(items,key=lambda i:i['priority'],reverse=True)
    selected=[]
    for act in sorted({i['act'] for i in items}):
        kinds=set()
        for item in ranked:
            if item['act']==act and item['kind'] not in kinds and len(kinds)<3:
                selected.append(item)
                kinds.add(item['kind'])
    return sorted(selected,key=lambda i:i['index'])


def build(path,output,workers):
    trace=json.loads(path.read_bytes())
    if trace['config']!=t.CONFIG or trace['runtime']!=t.runtime()[0].versions:
        raise ValueError('Configuration or runtime mismatch')
    if path.resolve()!=t.TRACE.resolve() and output.resolve()==REPORT.resolve():
        raise ValueError('Specify a private --output for a custom trace')
    stages={name:batch.assemble(path,name,workers) for name in batch.STAGES}
    if trace!=json.loads(path.read_bytes()):
        raise ValueError('Trace changed during analysis')
    from .chains import attach
    attach(trace,stages['paired'])
    rows=[]
    for node,description,attr,experiment in zip(trace['nodes'],stages['decisions'],stages['attribution'],
                                               stages['paired'],strict=True):
        rows.append(dict(index=node['index'],description=description,attribution=attr,
                         experiment=experiment,comparison=summarize_pairs(experiment)))
    tests=[x for row in rows for x in row['attribution']['tests']]
    summary=dict(steps=len(rows),experiments=sum(bool(r['experiment']['pairs']) for r in rows),
                 pairs=sum(len(r['experiment']['pairs']) for r in rows),
                 tested=sum(bool(r['attribution']['tests']) for r in rows),tests=len(tests),
                 changed=sum(any(x['flipped'] and x['comparison']=='same_actions'
                                 for x in r['attribution']['tests']) for r in rows))
    from .longer import compile_cases
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(dir=batch.CACHE) as scratch:
        snapshot=Path(scratch)/'timeline.json'
        snapshot.write_bytes(batch.encode(trace))
        longer=compile_cases(snapshot,workers)
    if trace!=json.loads(path.read_bytes()):
        raise ValueError('Trace changed during strategic comparison')
    result=dict(schema=SCHEMA,trace_sha256=batch.digest(batch.encode(trace)),
                signatures=versions(trace),summary=summary,longer=longer,
                highlights=select_highlights(trace,stages['attribution'],stages['paired']),
                strategy=stages['strategy'],rows=rows)
    result['checksum']=batch.digest(batch.encode(result))
    validate(result,trace)
    batch.atomic(output,gzip.compress(batch.encode(result),compresslevel=6,mtime=0))
    print(summary,output)


def validate(report,trace):
    if report.get('checksum')!=batch.digest(batch.encode({k:v for k,v in report.items() if k!='checksum'})):
        raise ValueError('Report checksum mismatch')
    legacy=report.get('signatures')!=versions(trace)
    if (report.get('schema')!=SCHEMA or report['trace_sha256']!=batch.digest(batch.encode(trace))
            or (legacy and (not report.get('signatures') or report['signatures']!=legacy_versions(trace)))
            or len(report['rows'])!=trace['steps']):
        raise ValueError('Report does not match this trace')
    from . import alignment
    from .longer import select
    for (_,index,b),entry in zip(select(trace),report['longer']['results'],strict=True):
        if (entry['index'],entry['action_a'],entry['action_b'])!=(index,trace['nodes'][index]['chosen'],b):
            raise ValueError('Mismatched strategic comparison')
        summary=t._summary(entry['pairs'],True)
        if not legacy:
            if not entry.get('alignment'):
                raise ValueError('Incorrect strategic alignment')
            audit=alignment.check(entry,saved=entry['alignment'])
            summary['endpoint_hp']=audit['hp']
        elif 'alignment' in entry:
            raise ValueError('Unexpected alignment in legacy report')
        if entry['summary']!=summary:
            raise ValueError('Incorrect strategic summary')
    for i,(row,n) in enumerate(zip(report['rows'],trace['nodes'],strict=True)):
        d=row['description']
        if (i!=row['index'] or n['index']!=i or not all(d.get(k) for k in ('context','title','reason','effect','caution'))
                or set(d['labels'])!={str(o['action']) for o in n['options']}):
            raise ValueError(f'Invalid lesson for step {i}')
        exp=row['experiment']
        if exp['pairs']:
            if exp['a']!=n['chosen'] or exp['b']==exp['a'] or str(exp['b']) not in d['labels']:
                raise ValueError(f'Invalid alternative at step {i}')
            for p in exp['pairs']:
                if any(p[k]['actions'][0]!=exp[k] for k in ('a','b')):
                    raise ValueError(f'Wrong first action at step {i}')
        if row['comparison']!=summarize_pairs(exp):
            raise ValueError(f'Inconsistent comparison at step {i}')


def load(directory):
    directory=Path(directory)
    trace=json.loads((directory/'timeline.json').read_bytes())
    report=json.loads(gzip.decompress((directory/'coach.json.gz').read_bytes()))
    validate(report,trace)
    return trace,report


def lesson(row, planner=None):
    """Provider-neutral hook. The caller may select the order of existing facts only."""
    d=row['description']
    facts=dict(context=d['context'],reason=d['reason'],actual=d['effect'],
               sensitivity=row['attribution']['summary'],comparison=row['comparison'],
               limits=d['caution']+' '+row['attribution']['limits'])
    prefix=f"step-{row['index']}/"
    catalog={prefix+k:v for k,v in facts.items()}
    order=list(catalog) if planner is None else planner(dict(catalog))
    if (type(order) is not list or not all(type(k) is str for k in order)
            or sorted(order)!=sorted(catalog) or order[-1]!=prefix+'limits'):
        raise ValueError('Invalid evidence IDs or missing limitations')
    return [dict(id=k,text=catalog[k]) for k in order]
