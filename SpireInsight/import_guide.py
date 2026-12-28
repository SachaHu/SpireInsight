"""Per-run replay diagnostics and reading order. Never consult example studies."""
import argparse
import json
from pathlib import Path
from . import alignment, batch, brief, coach, even

FILE='mechanisms.json'


def binding(trace,report):
    return dict(trace=report['trace_sha256'],report=report['checksum'],runtime=trace['runtime'],
                analysis=[batch.digest(Path(m.__file__).read_bytes().replace(b'\r\n',b'\n'))
                          for m in (brief,even,alignment)])


def read(directory,trace,report):
    doc=json.loads((directory/FILE).read_bytes())
    expected=binding(trace,report)
    prior=dict(expected,analysis=expected['analysis'][:-1]+[
        '9e370c06b1f389ad981da30cebdaedc86bd52f52b3a19e10b6e8674ac86d767d'])
    if (doc['binding'] not in (expected,prior) or
            doc['digest']!=batch.digest(batch.encode(doc['data']))):
        raise ValueError('Different analysis or trace')
    if set(doc['data']['extended'])!={str(v['index']) for v in report['longer']['results']}:
        raise ValueError('Incomplete alignment')
    for entry in report['longer']['results']:
        saved=doc['data']['extended'][str(entry['index'])]
        if not saved or alignment.check(entry,saved=saved)!=entry.get('alignment',saved):
            raise ValueError('Conflicting alignment')
    return doc['data']


def prepare(directory):
    directory=Path(directory).resolve()
    if not directory.is_relative_to((batch.HERE.parent/'private').resolve()):
        raise ValueError('choose a directory inside private/')
    trace,report=coach.load(directory)
    try:
        data=read(directory,trace,report)
    except (OSError,ValueError,KeyError,TypeError,IndexError):
        data=even.generate(trace,report)
        data['extended']=alignment.generate(trace,report)
    batch.atomic(directory/FILE,batch.encode(dict(binding=binding(trace,report),data=data,
                                                digest=batch.digest(batch.encode(data)))))
    print('Mechanisms:',len(data['rows']),directory/FILE)


def attach(guide,directory,trace,report):
    try:
        data=read(directory,trace,report)
        even.populate(guide,report,data,{})
        guide['extended']=data['extended']
    except (OSError,ValueError,KeyError,TypeError,IndexError):
        for x in guide['items']:
            x.pop('even',None)
        guide['warning']='本局机制附件缺失、损坏或版本不符。只使用报告内已核对的证据，可用 import_guide 为该目录重新生成。'
        guide['extended']={str(v['index']):v['alignment'] for v in report['longer']['results']
                           if 'alignment' in v}
    extended={v['index'] for v in report['longer']['results']}
    choices=[]
    for x,n in zip(guide['items'],trace['nodes'],strict=True):
        if not x.get('total'):
            continue
        i=x['index']
        disagreement=n['chosen']!=n['preferred']
        if disagreement and report['rows'][i]['experiment']['b']!=n['preferred']:
            raise ValueError('Disagreement does not compare to preferred move')
        audit=x.get('even',{})
        mechanisms=audit.get('fields',[])
        reasons=[]
        if disagreement:
            reasons.append('记录与首选不同')
        audit_long=guide.get('extended',{}).get(str(i))
        deltas=[v['hp'] for v in audit_long['pairs'] if 'hp' in v] if audit_long else []
        mixed=bool(deltas and min(deltas)<0<max(deltas))
        if audit_long:
            reasons.append('战后差值方向不一' if mixed else
                           f"战后可比 {len(deltas)}/{len(audit_long['pairs'])} 对")
        elif i in extended:
            reasons.append('已延长，未核对路径')
        if x['flip']:
            reasons.append('条件改变后首选翻转')
        if x['delta']:
            reasons.append(x['metric']+'差 '+ '、'.join(f'{v:+d}' for v in x['delta']))
        if mechanisms:
            reasons.append('比较'+mechanisms[0])
        mismatch=any(p['status']=='mismatch' for p in audit.get('pairs',[]))
        if mismatch:
            reasons.insert(int(disagreement),'节点或敌阵不齐')
        if not x['matched']:
            reasons.append('短期终点不齐')
        if x['outcome']:
            reasons.append('终局不同')
        if not reasons:
            reasons.append('对照替代动作' if x['matched'] else '核对终点不齐')
        score=(disagreement,x['outcome'],bool(x['matched']) and not mismatch,
               mixed,bool(deltas),bool(x['flip']),x['priority'],
               bool(mechanisms),bool(x['matched']),-i)
        choices.append((score,dict(index=i,floor=n['floor'],reason=' · '.join(reasons[:3]),
                                   kind=x['kind'],disagreement=disagreement)))
    selected=[]
    for deviation in (True,False):
        for diverse in (True,False):
            for _,c in sorted(choices,key=lambda v:v[0],reverse=True):
                if len(selected)>=5 or c['disagreement']!=deviation:
                    continue
                if any(v['kind']==c['kind'] and (diverse or v['floor']==c['floor']) for v in selected):
                    continue
                selected.append(c)
    guide['reading']=selected


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--directory',type=Path,required=True)
    prepare(parser.parse_args().directory)
