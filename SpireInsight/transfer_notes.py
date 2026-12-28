"""Keep observed conditions, policy sweeps and actual rollout endpoints separate."""
from . import transfer
import json

LABELS={'Cleave':'顺劈斩','Havoc':'破灭','Bloodletting':'放血','Barricade':'壁垒',
        'Fiend Fire':'恶魔之焰','Double Tap':'双发','Body Slam':'全身撞击',
        'Metallicize+':'金属化+','Heavy Blade+':'重刃+'}
CHANGES={'Battle Trance':'预升级战斗专注','EssenceOfSteel':'移除钢之精华','Fire Potion':'移除火焰药水',
         'all':'清空两瓶药水','Dexterity Potion':'移除敏捷药水','Defend_R':'预升级一张防御','Bloodletting':'预升级放血'}
GUIDES={
'71':('先补群伤，还是用血换能量？',
      '75/75 血，14 张牌。震荡波能给全体上易伤，已有战斗专注负责过牌。顺劈斩直接打多个目标，放血要再摸到值得支付生命的牌，才能把能量变成输出。',
      '预升级战斗专注后，满血时顺劈斩的偏好从 95.8% 降到 57.8%，仍排第一。已有过牌与缺少群伤是检查方向，不能从一次升级断言模型的内部动机。',
      '换一局先数稳定群伤，再找能量不足时经常打不出去的牌。若群伤够用、常有高费牌卡手，重新对比放血。本次没有测出让放血胜出的血线。'),
'314':('少哪瓶药会改变精英路线？',
       '68/75 血。先走第 3 列精英，之后最快一步到篝火。第 1 列现在就能休整，但再遇篝火最快要五步。两侧都可能经过 1 至 3 个精英，关键区别是先战还是先整备。',
       '试试把生命调到 43。带两瓶药时先打精英，移除钢之精华仍选精英，移除火焰药水就改选篝火。若打算把火焰药水留给首领，可以先用移除实验检查依赖程度。保留不用和没有药水仍有区别。',
       '先看路线能否满足钥匙目标，再算到下一次治疗前有几场硬仗。四个新种子中两局遇到精英和篝火分叉。7253 到 44 血才选精英，7251 即使满血仍选篝火。原局 #887 在第三幕还缺翡翠钥匙，篝火方向不再有精英，1–107 血始终选燃烧精英。未单独改变钥匙，不能确定原因或断言低血能赢。'),
'593':('壁垒需要启动时间，恶魔之焰需要手牌',
       '87/87 血，28 张牌。坚不可摧和重振精神能集中提供格挡，壁垒有机会把余量留给下一回合。已有两张黑暗之拥和无惧疼痛，恶魔之焰也能借消耗换来当回合输出。要比较的是先花能量部署，还是立刻处理威胁。',
       '满血时拿走敏捷药水，首选从壁垒变为恶魔之焰。再试 75 血，原牌组选恶魔之焰，保留药水并预升级一张防御则选壁垒。两个改动分别与原局比较，没有测试叠加。',
       '回看最近两场，找出格挡明显溢出且下一回合缺防的时刻。若很少溢出，或经常没余力部署，优先验证即时输出。不要把有格挡牌等同于每回合都有可留的格挡。'),
'940':('已有壁垒，为什么仍跳过全身撞击？',
       '106/111 血，36 张牌，已有壁垒。全身撞击需要先积累格挡并在合适回合抽到；跳过保持原有抽牌密度。已有配合组件只说明有机会触发，不能保证触发时机。',
       '把生命从 28 调到 27，再降到 14。中间一段首选是金属化+，继续降低生命又回到跳过。预升级放血后这一段消失。所有扫描点都没有把全身撞击排在首位。',
       '检查高格挡回合还剩多少能量，是否常能把攻击和格挡同时拿到。这里出现的是第三个候选插入，不能把策略简化为血越少越想拿防御牌。')
}


def interval(scan):
    return '，'.join(f"{r['low']}–{r['high']} 血选{scan['options'][str(r['action'])]}" for r in scan['ranges'])


def add(notes,trace,report):
    data=json.loads(transfer.OUT.read_bytes())
    if data['trace_sha256']!=report['trace_sha256'] or data['runtime']!=trace['runtime']:
        raise ValueError('Transfer sweeps belong to another model or timeline')
    for i,(title,factors,exercise,apply) in GUIDES.items():
        row=data['rows'][i]
        if row['observation']!=trace['nodes'][int(i)]['observation']:
            raise ValueError('Transfer observation mismatch')
        variants=[('原局',row['base'])]
        for v in row['variants']:
            if not v['same'] or v['scan']['options']!=row['base']['options']:
                raise ValueError('Action set changed')
            variants.append((CHANGES[v['item']],v['scan']))
        lines=[]
        for name,scan in variants:
            scan['options']={k:LABELS.get(v,v) for k,v in scan['options'].items()}
            scan['label']=name
            lines.append(name+' · '+interval(scan))
        note=notes[i]
        ev=note['evidence']
        ev['first_lesson']=note['text']
        ev['sweep']=row
        ev['independent']=data['holdout']
        if i=='314':
            ev['key_example']=dict(sweep=data['rows']['887'],decision=report['rows'][887]['description']['evidence'])
            outcomes='精英路线在 23 层结束首战，先休整的路线在 24 层结束。两组各三对都没有同层战后读数，不能判定哪条路线更省血。'
        else:
            def gaps(pairs):
                return '、'.join(f"{p['hp_difference']:+d}" if p['hp_difference'] else '0' for p in pairs)
            if any(p['hp_difference'] is None for p in ev['pairs']+ev['holdout']['pairs']):
                raise ValueError('Missing comparable endpoints')
            outcomes=(f"原局「{ev['action_a']['label']}」减「{ev['action_b']['label']}」的首战后生命差为 "
                      f"{gaps(ev['pairs'])}，同一起点另三对为 {gaps(ev['holdout']['pairs'])}。")
        note.update(title=title,text=factors,exercise=exercise,transfer=apply,intervals=lines,outcomes=outcomes,
                    caution='血线来自逐点修改生命后的模型首选，未在每个血量推演战果。首战结果只对应原局资源。独立四局首次选牌均未随血量翻转，选项和牌组各不相同。')
    from .route_notes import attach
    attach(notes['314'],trace['runtime'])
