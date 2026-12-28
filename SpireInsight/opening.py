"""Predefined A20H opening-order study, separate discovery and holdout seeds."""
import json
from concurrent.futures import ProcessPoolExecutor
from . import timeline as t, batch, paired, decisions
from .capture import observation_digest

GROUPS={'illustration':[42],'discovery':list(range(3200,3240)),'holdout':list(range(4200,4240))}
N=8
LIMIT=100
OUT=batch.HERE/'opening.json'


def pair_actions(ep):
    obs=ep.observation()
    _,legal,commands=t._actions(ep,obs)
    labels={act:t._label(act,commands[act],obs,'combat_turn') for act in legal}
    bash=next((a for a,s in labels.items() if s.startswith('Bash → ')),None)
    if bash is None:
        return
    strike=next((a for a,v in labels.items() if v==labels[bash].replace('Bash → ','Strike_R → ')),None)
    if strike is None:
        return
    return bash,strike,labels


def candidate(seed):
    ep=t.runtime()[0].episode(t.CONFIG,seed)
    prefix=[]
    while len(prefix)<80:
        obs=ep.observation()
        if t._scalars(obs,('turn',))['turn']:
            break
        move,_=t._policy(ep,obs,t._kind(obs))
        prefix.append(move)
        if ep.step(move):
            return
    else:
        return
    state=decisions.PublicState(obs,ep.deck())
    both=pair_actions(ep)
    if (not both or len(state.monsters)!=1 or state.stats['energy']!=3 or state.stats['turn']!=1
            or state.stats['floor']!=1):
        return
    boss=next(iter(state.monsters.values()))
    a,b,labels=both
    preferred,options=t._policy(ep,obs,t._kind(obs))
    return ep,dict(seed=seed,prefix=prefix,observation=observation_digest(obs),a=a,b=b,
                   enemy=boss,hp=state.stats['hp'],preferred=preferred,options=options)


def play(ep,case,key):
    policy=t.runtime()[0].net
    path=[]
    turns=[]
    second='Strike_R → ' if key=='a' else 'Bash → '
    for i in range(LIMIT):
        obs=ep.observation()
        info=paired.resources(obs)
        if not info['turn']:
            return dict(status='combat_end',end=info,turns=turns,path=path)
        if not turns or info['turn']!=turns[-1]['turn']:
            turns.append(dict(turn=info['turn'],hp=info['hp'],enemy=info['enemy_hp']))
        mask,legal,cmds=t._actions(ep,obs)
        if not i:
            action=case[key]
        elif i==1:
            if info['turn']!=1:
                return dict(status='order_unavailable',path=path,turns=turns)
            action=next((a for a in legal if t._label(a,cmds[a],obs,'combat_turn').startswith(second)),None)
            if action is None:
                return dict(status='order_unavailable',path=path,turns=turns)
        else:
            action=int(policy.greedy(obs,mask))
        label=t._label(action,cmds[action],obs,t._kind(obs))
        path.append(dict(action=action,label=label,turn=info['turn']))
        if ep.step(action):
            terminal,cut,won=t._finish(ep,1)
            return dict(status=cut or terminal,won=won,turns=turns,path=path)
        if i<2:
            path[-1]['enemy_after']=paired.resources(ep.observation())['enemy_hp']
    return dict(status='cut',turns=turns,path=path)


def measure(seed):
    result=candidate(seed)
    if not result:
        return dict(seed=seed,excluded=True)
    ep,case=result
    from sts_bridge.winif import world_seeds
    case['pairs']=[]
    for n in world_seeds(t.SAMPLING_SEED,seed,N):
        world=ep.copy()
        world.determinize(n)
        if observation_digest(world.observation())!=case['observation']:
            raise ValueError('Public root changed')
        case['pairs'].append(dict(world=str(n),a=play(world.copy(),case,'a'),b=play(world.copy(),case,'b')))
    return case


def stats(rows):
    counts=dict(screened=len(rows),eligible=0,pairs=0,ordered=0,more_damage=0,paired=0,
                higher=0,lower=0,equal=0,earlier=0,death_a=0,death_b=0,noncomparable=0)
    for case in rows:
        if case.get('excluded'):
            continue
        counts['eligible']+=1
        for p in case['pairs']:
            counts['pairs']+=1
            a,b=p['a'],p['b']
            if all(len(v['path'])>=2 and 'enemy_after' in v['path'][1] for v in (a,b)):
                counts['ordered']+=1
                counts['more_damage']+=int(a['path'][1]['enemy_after']<b['path'][1]['enemy_after'])
            for k in 'ab':
                counts['death_'+k]+=int(p[k]['status']=='DEATH')
            if a['status']==b['status']=='combat_end' and min(len(a['path']),len(b['path']))>=2:
                counts['paired']+=1
                d=a['end']['hp']-b['end']['hp']
                counts['higher' if d>0 else 'lower' if d<0 else 'equal']+=1
                counts['earlier']+=int(len(a['turns'])<len(b['turns']))
            else:
                counts['noncomparable']+=1
    return counts


def main():
    with ProcessPoolExecutor(max_workers=4) as pool:
        cases=list(pool.map(measure,sum(GROUPS.values(),[])))
    groups={k:stats([row for row in cases if row['seed'] in seeds]) for k,seeds in GROUPS.items()}
    print(groups)
    batch.atomic(OUT,batch.encode(dict(groups=groups,seeds=GROUPS,cases=cases,n=N,
                                       runtime=t.runtime()[0].versions,config=t.CONFIG,
                                       script=batch.digest(__import__('pathlib').Path(__file__).read_bytes().replace(b'\r\n',b'\n')))))


if __name__=='__main__':
    main()
