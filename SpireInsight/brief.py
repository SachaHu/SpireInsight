"""Read-only evidence index over a validated report. Never alter its checksum."""
from collections import Counter, defaultdict
import re

POWERS={
    'Dark Embrace':'下次消耗能否补到本回合还付得起的牌？',
    'Feel No Pain':'第一张消耗牌出现前，还要扛几次攻击？',
    'Inflame':'接下来能打几段攻击，敌人能否在加力量前就被击倒？',
    'Metallicize':'战斗还会持续几个回合，回合末格挡有几次能挡到伤害？',
    'Barricade':'本回合能否留下富余格挡，下回合用得上吗？',
    'Fire Breathing':'下次抽到状态或诅咒时，场上还有几个敌人？',
    'Rupture':'还会主动失去几次生命，之后能跟上攻击吗？',
}
STOPS={'next_turn':'下回合','map':'地图','battle_start':'开战','combat_end':'战后'}
FIELDS={'hp':'生命','potions':'药水数','enemy_hp':'敌方总生命','gold':'金币','deck_size':'牌数','max_hp':'生命上限'}


def category(n,action):
    if action['verb']=='PLAY' and action.get('card',{}).get('type')=='POWER':
        return 'power'
    return n['kind']


def question(kind,ev,b):
    a=ev['action']
    x=ev['before']
    card=a.get('card') or {}
    other=b.get('card') or {}
    if kind=='power':
        return f"现在有 {x['energy']} 能量。"+POWERS.get(card['id'],'效果首次触发前，能否撑过眼前的攻击？')
    if kind=='card_choice':
        src=ev.get('selection') or {}
        origin=src.get('opened_by') or '战斗内选择'
        return f"{origin}提供临时选择。第 {x['turn']} 回合，{card.get('name','这张牌')}的效果能在下一次受击前兑现吗？"
    if kind=='card_reward':
        if b.get('verb')=='USE_POTION':
            return '喝药之后还可能拿同一张牌。若想检验这张牌的价值，另选跳过做对照，追到下一场战斗。'
        c=card or other
        if not c:
            return '对照跳过，下一次抽牌最希望拿到哪张？'
        hook={'ATTACK':'能否把击杀提前一回合','SKILL':'能否赶在最危险的回合上手',
              'POWER':'生效前能否腾出能量部署'}.get(c['type'],'上手时能否用掉')
        return f"牌组已有 {c['same_deck_count']} 张同名牌。{c['name']}{hook}？再看它会挤掉哪张牌的出手机会。"
    if kind=='shop':
        def price(item):
            return (item.get('card') or item.get('option') or {}).get('price')
        if price(a) and price(b):
            left=x['gold']-price(a)-price(b)
            return f"只按两项标价合计，{'还剩 '+str(left) if left>=0 else '还差 '+str(-left)} 金币。核对离店前是否都买到，别把购买顺序当作二选一。"
        return f"手里有 {x['gold']} 金币。对照离店余额和最终牌组，这一步只是打开菜单，还是已经花钱？"
    if kind=='map':
        def route(item):
            p=item.get('option',{}).get('path')
            if not p:
                return None
            return f"{p['end_elite_min']}–{p['end_elite_max']} 个精英"
        if route(a) and route(b):
            return f"两路后续范围分别为 {route(a)}、{route(b)}。先核对下次休整前的硬仗，再看钥匙能否补齐。"
        return '沿下一层的实际去向核对，先用药和直接选路是否走到了同一房间？'
    if kind=='campfire':
        heal=max(item.get('option',{}).get('heal',0) for item in (a,b))
        if heal:
            return f"休息标示回复 {heal}，按当前上限最多补 {min(heal,x['max_hp']-x['hp'])} 血。升级能赶上下场关键回合吗？"
        if b.get('verb')=='USE_POTION':
            return '先喝药后仍可能升级。比较离开篝火时的生命和剩余药水，别把用药当作放弃升级。'
        return '若推迟拿红钥匙，之后还有几次可达的篝火？留一次给治疗后还够吗？'
    if kind=='combat_turn':
        danger=ev['danger']
        if a['verb']=='USE_POTION' or b.get('verb')=='USE_POTION':
            return '多留的生命花了哪瓶药？下一场硬仗还能用什么替代它？'
        if danger['hidden']:
            return '敌方意图不可见。分别考虑攻击与非攻击时，哪种出牌还能保留应对手段？'
        if danger['shown_damage']>x['block']:
            return f"显示来袭 {danger['shown_damage']}，已有 {x['block']} 格挡。能先击倒攻击者，还是需要留能量防守？"
        if a['verb']=='END_TURN':
            return f"还剩 {x['energy']} 能量。再出一张会消耗关键牌或触发额外代价吗？"
        if card.get('type')=='ATTACK':
            return '如果两张都能打，交换顺序后还能打到同一目标吗？对照回合末敌方剩余生命。'
        return f"手里 {x['hand_size']} 张牌，剩 {x['energy']} 能量。先打这张后，下一张关键牌还付得起吗？"
    if kind in ('hand_select','grid_select','deck_select'):
        return f"此处要完成「{a['label']}」。看选择后实际去向，下一次需要这张牌时还能拿到吗？"
    if kind=='combat_reward':
        return '看回到地图时真正带走了哪些奖励，先领奖与直接离开会错过什么？'
    if kind=='boss_relic':
        return '下一幕第一场战斗能立刻兑现什么？再看接下来整幕必须承担的代价。'
    return f"现在有 {x['hp']} 血、{x['gold']} 金币。哪项代价立即支付，哪项收益还要等后续事件？"


def pivot(row,preferred):
    labels=row['description']['labels']
    def meaning(action):
        return re.sub(r'（手牌 \d+）','',labels.get(str(action),''))
    options=[]
    for i,v in enumerate(row['attribution']['tests']):
        before=preferred
        if (v['type']=='game_edit' and v['comparison']=='same_actions' and v['flipped']
                and meaning(v['preferred']) and meaning(before)!=meaning(v['preferred'])):
            options.append((abs(v['before']-v['after']),i,v))
    if options:
        _,i,v=max(options)
        return dict(test=i,factor=v['factor'],winner=labels[str(v['preferred'])])


def campfire_paths(e):
    from .decisions import CARDS
    def side(branch):
        steps=branch['sequence']
        for prev,s in zip(steps,steps[1:]):
            if prev['label']=='升级' and (prev['after'] or {}).get('kind')=='deck_select':
                return '升级'+CARDS.get(s['label'],s['label'])
        return ' → '.join(s['label'] for s in steps)
    return [[side(p[k]) for k in 'ab'] for p in e['pairs'] if p['matched']]


def return_steps(n,e):
    """An identical observed command label at the same decision kind, not card identity."""
    if n['kind'] not in ('combat_turn','card_reward','campfire'):
        return []
    labels={o['action']:o['label'] for o in n['options']}
    name=labels[e['a']]
    if name==labels[e['b']] or name in ('结束回合','跳过','确认','继续'):
        return []
    hits=[]
    for p in e['pairs']:
        seq=p['b']['sequence']
        for j in range(1,len(seq)):
            previous=seq[j-1]['after']
            if previous and previous['kind']==n['kind'] and seq[j]['label']==name:
                hits.append([p['seed'],j+1])
                break
    return hits


def summarize(n,row):
    ev=row['description']['evidence']
    e=row['experiment']
    kind=category(n,ev['action'])
    base=dict(index=n['index'],kind=kind,source=n['observation'])
    if not e['pairs']:
        return dict(base,level='single' if len(n['options'])==1 else 'unavailable',priority=0)
    labels=row['description']['labels']
    other=next((v for v in ev['alternatives'] if v['id']==e['b']),{})
    matches=[p for p in e['pairs'] if p['matched']]
    metrics={}
    for field in FIELDS:
        if field=='enemy_hp' and not all(p['a']['stop']=='next_turn' and p['a']['roster']==p['b']['roster'] for p in matches):
            continue
        values=[p['a']['end'][field]-p['b']['end'][field] for p in matches]
        if any(values):
            metrics[field]=values
    gap=max(map(abs,metrics.get('hp',[])),default=0)
    flip=pivot(row,n['preferred'])
    outcome=any(p['a'].get('won') is not None and p['b'].get('won') is not None
                and p['a']['won']!=p['b']['won'] for p in e['pairs'])
    priority=2 if outcome or gap>=6 or n['chosen']!=n['preferred'] else 1 if flip or gap else 0
    level=('unaligned' if not matches else 'partial' if len(matches)<len(e['pairs']) else
           'contrast' if metrics else 'flat')
    signal=next(iter(metrics),None)
    boundary='、'.join(dict.fromkeys(STOPS[p['a']['stop']] for p in matches))
    if kind=='campfire':
        base['fire']=campfire_paths(e)
    return dict(base,level=level,priority=priority,a=labels[str(e['a'])],b=labels[str(e['b'])],
                returns=return_steps(n,e),
                total=len(e['pairs']),matched=len(matches),boundary=boundary,
                metric=FIELDS.get(signal),delta=metrics.get(signal),flip=flip,
                question=question(kind,ev,other),outcome=outcome)


def compile_guide(trace,report):
    groups=defaultdict(Counter)
    items=[]
    for n,r in zip(trace['nodes'],report['rows'],strict=True):
        if n['index']!=r['index']:
            raise ValueError('Guide alignment')
        item=summarize(n,r)
        counts=groups[item['kind']]
        counts['total']+=1
        counts[item['level']]+=1
        counts['paired']+=bool(r['experiment']['pairs'])
        counts['direct']+=bool(item.get('flip'))
        counts['priority']+=item['priority']==2
        counts['hp_signal']+=any(p['matched'] and p['a']['end']['hp']!=p['b']['end']['hp']
                                 for p in r['experiment']['pairs'])
        counts['reason_names_b']+=bool(item.get('b') and item['b'] in r['description']['reason'])
        counts['linked']+=bool(item.get('question') and item['a'] and item['b'] and item['source'])
        counts['deferred']+=bool(item.get('returns'))
        items.append(item)
    return dict(groups=dict(groups),items=items)


def outcome(d):
    diff=[]
    wins=[0,0]
    for p in d['pairs']:
        a,b=p['a'],p['b']
        if (a['stop']==b['stop']=='combat_end' and
                all(a['end'][k]==b['end'][k] for k in ('act','floor'))):
            diff.append(a['end']['hp']-b['end']['hp'])
        for j,v in enumerate((a,b)):
            wins[j]+=v['won'] is True
    return diff,wins


def enrich(guide,trace,report):
    import json
    from . import deploy_study, power_check, shop_course, even
    even.attach(guide,trace,report)
    if shop_course.OUT.is_file():
        for i,c in shop_course.build_cards(trace,report).items():
            guide['items'][int(i)]['shop']=c
    if not deploy_study.OUT.is_file() or not power_check.OUT.is_file():
        return
    data=json.loads(deploy_study.OUT.read_bytes())
    if data['trace']!=report['trace_sha256'] or data.get('report_checksum')!=report['checksum']:
        return
    hold=json.loads(power_check.OUT.read_bytes())
    if data['runtime']!=trace['runtime'] or hold['runtime']!=trace['runtime']:
        return
    for d in data['rows']:
        i=d['index']
        e=report['rows'][i]['experiment']
        if (d['a'],d['b'])!=(e['a'],e['b']) or {p['seed'] for p in d['pairs']}&{p['seed'] for p in e['pairs']}:
            raise ValueError('Unexpected comparison')
        diff,wins=outcome(d)
        if len(diff)==8:
            text=f"战后生命差（实走减替代）为 {'、'.join(f'{v:+d}' for v in diff)}。"
            if not any(diff):
                text+='这批战后读数全部持平。回看途中回血与用药，不能据此认定两边代价相同。'
            elif min(diff)<0<max(diff):
                text+='两边都出现过多留血的样本。先检查哪一回合失血，再判断能不能等到能力生效。'
        elif wins==[8,8]:
            text='两侧各 8 次模拟击心胜利。没有可比的战后生命，不据此估计总体胜率。'
        else:
            raise ValueError('Review unexpected endpoint')
        guide['items'][i]['deep']=dict(text=text,evidence=d)
    hold_rows=[]
    for row in hold['rows']:
        if row.get('excluded'):
            continue
        diffs,_=outcome(row)
        if len(diffs)!=3:
            raise ValueError('Missing combat endpoint')
        hold_rows.append([row['seed'],row['labels'][str(row['a'])],row['labels'][str(row['b'])],diffs])
    guide['power_check']=dict(rows=hold_rows,evidence=hold)


if __name__=='__main__':
    from . import coach,batch
    trace,report=coach.load(batch.HERE)
    guide=compile_guide(trace,report)
    enrich(guide,trace,report)
    for k,v in guide['groups'].items():
        print(k,dict(v))
    print('all',dict(sum(guide['groups'].values(),Counter())))
    print('combat extensions',[x['index'] for x in guide['items'] if x.get('deep')])
