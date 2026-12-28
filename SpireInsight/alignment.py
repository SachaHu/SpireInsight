"""Validate battle endpoints from archived actions without changing the signed report."""
from . import timeline as t
from .capture import observation_digest


def replay(ep,branch):
    path=[]
    fight=None
    for a in branch['actions']:
        obs=ep.observation()
        state=t._scalars(obs,('act','floor','turn','room_kind'))
        if not path or path[-1][:2]!=[state['act'],state['floor']]:
            path.append([state['act'],state['floor'],state['room_kind'],
                         [i for i,r in enumerate(obs['map'][0]) if int(r[2])&2]])
        if state['turn'] and fight is None:
            fight=[[int(r[0]),int(r[1]),int(r[3])] for r in obs['monsters'][0] if r[0]]
        if ep.step(a):
            raise ValueError('Unexpected terminal in saved combat')
    obs=ep.observation()
    if t._scalars(obs,t.RESOURCES)!=branch['end']:
        raise ValueError('Different combat endpoint')
    return dict(path=path,enemy=fight,kind=t._kind(obs),turn=t._scalars(obs,('turn',))['turn'])


def check(result,root=None,*,saved=None):
    """Use live replay or re-evaluate bound replay facts on a read-only install."""
    pairs=[]
    valid=[]
    for j,p in enumerate(result['pairs']):
        a,b=p['a'],p['b']
        record=dict(world=p['seed'],reason=None)
        pairs.append(record)
        if a['cut'] or b['cut']:
            record['reason']='截断'
        elif any(s['stop']!='combat_end' or not s['end'] or s['terminal'] is not None for s in (a,b)):
            record['reason']='终局或无战后读数'
        elif any(a['end'][k]!=b['end'][k] for k in ('act','floor')):
            record['reason']='战后楼层不同'
        elif root is None and saved is None:
            record['reason']='未核对路径'
        else:
            if saved is not None:
                facts=saved['pairs'][j]
                left,right=facts['a'],facts['b']
            else:
                world=root.copy()
                world.determinize(int(p['seed']))
                if observation_digest(world.observation())!=observation_digest(root.observation()):
                    raise ValueError('Root mismatch')
                left,right=[replay(world.copy(),s) for s in (a,b)]
            record.update(a=left,b=right)
            if not left['path'] or left['path']!=right['path'] or any(len(step[3])!=1 for step in left['path']):
                record['reason']='路线不同或节点不明'
            elif left['enemy']!=right['enemy'] or not left['enemy']:
                record['reason']='遭遇不同或缺失'
            elif left['kind']!=right['kind'] or left['turn'] or right['turn']:
                record['reason']='出口类型不同或战斗未结束'
        if not record['reason']:
            valid.append((a['end']['hp'],b['end']['hp']))
            record['hp']=valid[-1][0]-valid[-1][1]
    audit=dict(strict=root is not None or saved is not None,pairs=pairs,hp=t._statistics(valid,result['requested']))
    if saved is not None and saved!=audit:
        raise ValueError('Inconsistent archived battle alignment')
    return audit


def generate(trace,report):
    longer={r['index']:r for r in report['longer']['results']}
    out={}
    if not longer:
        return out
    ep=t.replay(0,trace)
    for n in trace['nodes']:
        i=n['index']
        if i in longer:
            t._check_node(ep,i,n)
            out[str(i)]=check(longer[i],ep)
            if len(out)==len(longer):
                return out
        ep.step(n['chosen'])
    raise ValueError('Unknown strategic step')
