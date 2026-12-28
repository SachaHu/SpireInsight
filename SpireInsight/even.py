"""Audit the old flat class by replaying commands only. Never inspect hidden deck order."""
from collections import Counter
import json
from . import batch, brief, coach, decisions, paired, timeline as t
from .capture import observation_digest

OUT=batch.HERE/'even.json'
ZONES={'HAND':'手牌与费用','DRAW':'抽牌堆构成','DISCARD':'弃牌堆构成','EXHAUST':'消耗堆构成'}


def features(ep,obs):
    s=decisions.PublicState(obs,ep.deck())
    _,legal,commands=t._actions(ep,obs)
    # Preserve duplicate counts, erase hand slots and never ascribe order to piles.
    cards={v:[] for v in ZONES.values()}
    for i,row in enumerate(obs['cards'][0]):
        if not row[0]:
            continue
        loc=s.enum('loc',int(row[1]))
        if loc not in ZONES:
            continue
        label=s.label('card',int(row[0]),int(row[4]))
        if loc=='HAND':
            cost=int(row[6])
            label+=' · '+('免费' if s.cell('cards_b',i,'free_to_play_once') else
                         str(cost)+'费' if cost>=0 else 'X费' if cost==-1 else '特殊费用')
        cards[ZONES[loc]].extend([label]*int(row[3]))
        if loc in ('DRAW','DISCARD') and int(row[2])>=0:
            cards.setdefault(ZONES[loc]+'位置',[]).append(f'{label} · {int(row[2])}')
    inventory=[s.label('card',s.names['card'].index(c['id'])+1,c['upgrades']) for c in ep.deck()]
    options=[t._label(a,commands[a],obs,s.kind) for a in legal]
    power_names={'Strength':'力量','Weakened':'虚弱','Vulnerable':'易伤','Plated Armor':'多层护甲'}
    powers=[('玩家' if slot==0 else f'敌人{slot}')+' '+power_names.get(name,decisions.CARDS.get(name,name))+f' ×{amount}'
            for (slot,name),amount in s.powers.items()]
    enemies=[f"{m['name']} {m['hp']}血 {m['block']}格挡" for m in s.monsters.values()]
    intents=[f"{m['name']} "+decisions.INTENTS.get(m['intent'],m['intent'])+(f" {m['intent_dmg']}×{m['intent_hits']}" if m['intent'].startswith('ATTACK') else '')
             for m in s.monsters.values()] if not s.stats['runic_dome'] else []
    return {**cards,'能力与状态':powers,'能量':s.stats['energy'],'格挡':s.stats['block'],
            '敌方意图':intents,'敌方分布':enemies,'可选指令':options,'牌组':inventory,
            '遗物':list(s.relics.values()),'药水种类':list(s.potions.values()),
            '钥匙':[k for k in ('ruby_key','emerald_key','sapphire_key') if s.stats[k]]}


def contrast(a,b):
    changed={}
    for field,x in a.items():
        y=b[field]
        if isinstance(x,int):
            if x!=y:
                changed[field]=[x,y]
        else:
            left,right=Counter(x),Counter(y)
            if left!=right:
                changed[field]=[sorted((left-right).elements()),sorted((right-left).elements())]
    return changed


def trajectory(n,p):
    seq=p['b']['sequence']
    label=p['a']['sequence'][0]['label']
    hits=[(j+1,s['label']) for j,s in enumerate(seq)
          if j==0 or (seq[j-1]['after'] or {}).get('kind')==n['kind']]
    for step,name in hits:
        if name==label:
            return dict(status='later' if step>1 else 'same_label',step=step)
    if n['kind']=='combat_turn' and ' → ' in label:
        for step,name in hits:
            if name.split(' → ')[0]==label.split(' → ')[0]:
                return dict(status='other_target',step=step)
    if n['kind'] in ('card_reward','card_choice','boss_relic','campfire','deck_select'):
        if not hits[0][1].startswith(('使用 ','丢弃 ')):
            return dict(status='replaced',step=1)
    return dict(status='absent')


def inspect(ep,n,p):
    world=ep.copy()
    world.determinize(int(p['seed']))
    if observation_digest(world.observation())!=n['observation']:
        raise ValueError('Visible root mismatch')
    ends=[]
    for k in 'ab':
        branch=world.copy()
        for move in p[k]['actions']:
            if branch.step(move):
                raise ValueError('Expected a decision')
        obs=branch.observation()
        if paired.resources(obs)!=p[k]['end']:
            raise ValueError('Short endpoint mismatch')
        ends.append((branch,obs))
    def key(obs):
        return [t._scalars(obs,('act','floor','turn')),t._kind(obs),
                [i for i,r in enumerate(obs['map'][0]) if int(r[2])&2],
                [[int(r[0]),int(r[1])] for r in obs['monsters'][0] if r[0]]]
    keys=[key(obs) for _,obs in ends]
    hashes=[observation_digest(obs) for _,obs in ends]
    row=dict(seed=p['seed'],stop=p['a']['stop'],keys=keys,digests=hashes,action=trajectory(n,p))
    if keys[0]!=keys[1]:
        return dict(row,status='mismatch',changes={})
    states=[features(*end) for end in ends]
    changes=contrast(*states)
    row['options']=[len(s['可选指令']) for s in states]
    row['engine_counts']=[len(branch.engine_actions()) for branch,_ in ends]
    status='changed' if changes else 'identical' if hashes[0]==hashes[1] else 'other'
    if status=='other':
        a,b=[obs for _,obs in ends]
        row['tables']=[k for k in ('scalars','cards','cards_b','powers','mask','hand_dmg')
                       if k in a and (a[k]!=b[k]).any()]
        prev=[t._scalars(obs,('last_card_type',))['last_card_type'] for obs in (a,b)]
        if prev[0]!=prev[1]:
            row['previous']=[t.runtime()[1].enums['card_type'][v] for v in prev]
    return dict(row,status=status,changes=changes)


def generate(trace,report):
    root=t.replay(0,trace)
    out={}
    for n,r in zip(trace['nodes'],report['rows'],strict=True):
        if brief.summarize(n,r)['level']=='flat':
            t._check_node(root,n['index'],n)
            out[str(n['index'])]=[inspect(root,n,p) for p in r['experiment']['pairs']]
        root.step(n['chosen'])
    return dict(checksum=report['checksum'],rows=out)


LESSONS={
    '550':'直接结束回合，还是先用战吼安排下回合？两对的下一回合策略候选指令数分别是 11 对 15、13 对 15。再过一回合敌阵已经不同，跳过这次读数。战后直接结束的一侧分别少 1、3 血。先检查放回牌顶的牌能否赶上下一次受击，选项更多本身不保证收益。',
    '952':'先部署无惧疼痛还是燃烧？替代路线随后也打了无惧疼痛。第一对只在实走侧看到三名敌人虚弱，第二对方向反过来。检查威吓是否实际打出，别只按第一张能力牌推断减伤。两对战后生命均持平。',
    '1203':'先飞身踢或先愤怒，第二对到下回合格挡为 28 对 86，玩家力量却为 22 对 19。再过一回合实走侧少 6 血，战后持平。格挡能否留下、下次攻击是否足够大，比孤立看格挡数字更有用。',
    '970':'第二对先痛击，下一手里出现两张晕眩。先耸肩无视的分支在这场战斗余下的决策中没有再对同一目标打出同名痛击。再过一回合实走侧少 4 血，战后持平。比较手牌时先扣掉不能主动打出的牌。',
    '951':'先战斗专注还是威吓？第一对看到敌方虚弱层数为 4 对 6。若敌人很快就会倒下，多出来的两层未必能赶上下一次攻击。两对战后生命都持平。',
    '1291':'先耸肩无视或先用能力药水。第一对下一回合观察相同，第二对能量 3 对 2，手牌差异包括灼伤和虚空。再过一回合第二对实走侧多 25 血，最后两对两侧均模拟击心胜利。能量差伴随其他变化，不能单独解释生命差。'
}


def populate(guide,report,data,long):
    if data['checksum']!=report['checksum'] or set(data['rows'])!={
            str(x['index']) for x in guide['items'] if x['level']=='flat'}:
        raise ValueError('Mechanism coverage mismatch')
    deep=long.get('rows',{}) if long.get('checksum')==data['checksum'] else {}
    counts=Counter()
    for i,pairs in data['rows'].items():
        entry=guide['items'][int(i)]
        seeds=[p['seed'] for p in report['rows'][int(i)]['experiment']['pairs']]
        if entry['level']!='flat' or [p['seed'] for p in pairs]!=seeds:
            raise ValueError('Unbound short comparison')
        changes=list(dict.fromkeys(k for p in pairs for k in p['changes']))
        status=('changed' if changes else 'identical' if all(p['status']=='identical' for p in pairs)
                else 'mismatch' if any(p['status']=='mismatch' for p in pairs) else 'other')
        counts[status]+=1
        item=dict(category=status,fields=changes,pairs=pairs)
        if i in deep:
            if [p['seed'] for p in deep[i]]!=seeds:
                raise ValueError('Different continuation worlds')
            item.update(long=deep[i],lesson=LESSONS.get(i,''),focus=long['picks'][i])
        entry['even']=item
    guide['even']=dict(counts=dict(counts),total=sum(counts.values()))


def attach(guide,trace,report):
    from . import even_long, even_hold
    if not OUT.is_file():
        return
    data=json.loads(OUT.read_bytes())
    if data['checksum']!=report['checksum']:
        return
    long=json.loads(even_long.OUT.read_bytes()) if even_long.OUT.is_file() else {}
    populate(guide,report,data,long)
    if even_hold.OUT.is_file():
        guide['even']['holdout']=even_hold.summary(trace['runtime'])


if __name__=='__main__':
    data=generate(*coach.load(batch.HERE))
    batch.atomic(OUT,batch.encode(data))
    print(Counter(p['status'] for pairs in data['rows'].values() for p in pairs))
