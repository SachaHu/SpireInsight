"""Follow the original hidden worlds to one more turn and the combat boundary."""
from concurrent.futures import ProcessPoolExecutor
import json
from . import even, batch, coach, timeline as t
from .capture import observation_digest

OUT=batch.HERE/'even_long.json'


def select(rows):
    picks={}
    for field in ('格挡','手牌与费用','可选指令','敌方意图','能力与状态','能量'):
        def score(i):
            total=0
            for p in rows[i]:
                if p['stop']!='next_turn' or p['status']=='mismatch':
                    return 0
                a,b=p['changes'].get(field,(0,0))
                total+=abs(a-b) if isinstance(a,int) else len(a)+len(b)
            return total
        key=max(rows,key=lambda i:(score(i),-int(i)))
        if score(key):
            picks.setdefault(key,[]).append(field)
    return picks


def extend(ep,short,expected,recorded=None):
    from sts_bridge.shadow import network_mask
    policy=t.runtime()[0].net
    root_kind=t._kind(ep.observation())
    label=expected['label']
    for a in short['actions']:
        if ep.step(a):
            raise ValueError('Unexpected terminal')
    obs=ep.observation()
    if observation_digest(obs)!=expected['digest']:
        raise ValueError('Continuation not bound to recorded endpoint')
    start=t._scalars(obs,('act','floor','turn'))
    moves=[]
    result=dict(actions=moves,second=None,stop='limit',end=None,first_seen=None)
    for j in range(301):
        obs=ep.observation()
        state=t._scalars(obs,('act','floor','turn','hp','max_hp','energy','block'))
        state['kind']=t._kind(obs)
        if (state['act'],state['floor'])!=(start['act'],start['floor']):
            result['stop']='different_floor'
            break
        state['roster']=[[int(x[0]),int(x[1])] for x in obs['monsters'][0] if x[0]]
        if state['turn']==0:
            result.update(end=state,stop='combat_end')
            break
        if state['turn']==start['turn']+1 and result['second'] is None:
            result['second']=state
        if j==300:
            break
        a=recorded[j] if recorded is not None else int(policy.greedy(obs,network_mask(ep,obs['mask'][0])))
        if (not result['first_seen'] and state['kind']==root_kind
            and t._label(a,dict(ep.engine_actions())[a],obs,state['kind'])==label):
            result['first_seen']=[j+1,state['turn']]
        moves.append(a)
        if ep.step(a):
            terminal,cut,won=t._finish(ep,state['act'])
            result.update(stop=cut or 'terminal',terminal=terminal,cut=cut,won=won)
            break
    return result


def difference(a,b):
    if a and b and all(a[k]==b[k] for k in ('act','floor','turn','kind','roster')):
        return a['hp']-b['hp']


def study(job):
    i,pairs,details,saved=job
    root=t.replay(int(i))
    result=[]
    for j,(pair,detail) in enumerate(zip(pairs,details,strict=True)):
        world=root.copy()
        world.determinize(int(pair['seed']))
        if pair['seed']!=detail['seed'] or observation_digest(world.observation())!=observation_digest(root.observation()):
            raise ValueError('World mismatch')
        row=dict(seed=pair['seed'])
        for idx,k in enumerate('ab'):
            expected=dict(label=pair['a']['sequence'][0]['label'],digest=detail['digests'][idx])
            row[k]=extend(world.copy(),pair[k],expected,None if saved is None else saved[j][k]['actions'])
        for field in ('second','end'):
            row[field]=difference(row['a'][field],row['b'][field])
        result.append(row)
    return i,result


if __name__=='__main__':
    data=json.loads(even.OUT.read_bytes())
    _,report=coach.load(batch.HERE)
    if data['checksum']!=report['checksum']:
        raise ValueError('Wrong timeline')
    picks=select(data['rows'])
    jobs=[(i,report['rows'][int(i)]['experiment']['pairs'],data['rows'][i],None) for i in picks]
    with ProcessPoolExecutor(max_workers=3) as pool:
        results=dict(pool.map(study,jobs))
    batch.atomic(OUT,batch.encode(dict(checksum=data['checksum'],picks=picks,rows=results)))
