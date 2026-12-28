"""Render local, evidence-linked lessons from checked experiment outputs."""
from html import escape
import json
from . import batch, coach, draft_study, opening, horizon
from .follow_through import OUT
from .draft_terminal import OUTPUT as TERMINAL


def read(path):
    return json.loads(path.read_bytes())


def check(ok):
    if not ok:
        raise ValueError('Research evidence mismatch. Regenerate the related study.')


def counts(data,key):
    return sum(r[key]['stop']=='VICTORY' for r in data)


def validate_groups(data,groups,summary,key):
    check(data['seeds']==groups)
    seeds=sum(groups.values(),[])
    check(len(seeds)==len(set(seeds)) and [r['seed'] for r in data['cases']]==seeds)
    for name,ids in groups.items():
        rows=[r for r in data['cases'] if r['seed'] in ids]
        check(summary(rows)==data[key][name])


def lessons(trace,r,archive=None):
    if r['trace_sha256']!=horizon.BUNDLED_TRACE:
        return {}
    h=archive if archive is not None else horizon.archived(r)
    base=horizon.build(trace,r,h['extended'])
    check(h['trace_sha256']==r['trace_sha256'])
    notes=h['rows']
    for i,row in base['rows'].items():
        saved=notes[i]
        check(saved['text'].startswith(row['text']) and saved['title']==row['title'] and
              {k:v for k,v in saved['evidence'].items() if k!='holdout'}==row['evidence'])
    op=read(opening.OUT)
    draft=read(draft_study.OUTPUT)
    endings=read(TERMINAL)
    follow=read(OUT)
    check(follow['trace_sha256']==r['trace_sha256'] and op['runtime']==draft['runtime']==follow['runtime']==trace['runtime'])
    validate_groups(op,opening.GROUPS,opening.stats,'groups')
    validate_groups(draft,draft_study.SEEDS,draft_study.summary,'results')
    check(op['cases'][0]['observation']==trace['nodes'][4]['observation'])
    oh=op['groups']['holdout']
    od=op['groups']['discovery']
    negative=next(c for c in op['cases'] if c['seed']==3207)['pairs'][0]
    a,b=negative['a']['end'],negative['b']['end']
    notes['4']=dict(title='多打 3 点伤害，能多留多少血？',
        text=f"先痛击让打击吃到易伤。固定这两张牌的出牌顺序后，再让模型接手。留出组 40 局中有 {oh['eligible']} 局符合开局条件。"
             f"先痛击在 {oh['more_damage']}/{oh['ordered']} 对里打出更多即时伤害，却只有 {oh['higher']} 对战后血量更高，"
             f"{oh['equal']} 对相同。关键在于能否提早结束战斗、少挨一次攻击。"
             f"发现组有 {od['lower']} 对生命更低。种子 3207 第一对，先痛击剩 {a['hp']} 血和 {a['potions']} 瓶药，"
             f"先打击剩 {b['hp']} 血和 {b['potions']} 瓶药。看战后生命时也要核对药水消耗。",
        caution='仅限第一层单敌、首回合三能量且两张牌都可用的局面。每局八个隐藏世界。这里强制了两步，遇到来袭攻击时还应单独比较防御。',evidence=op)
    example=draft['cases'][0]
    check(example['observation']==trace['nodes'][15]['observation'] and
          endings['case_sha']==batch.digest(batch.encode(example)) and
          [x['world'] for x in example['pairs']]==[x['world'] for x in endings['pairs']])
    gaps=[draft_study.differences(p) for p in example['pairs']]
    third='、'.join(f'{d[2]:+d}' for d in gaps)
    hp=draft['results']['holdout']
    stage=hp['stages'][2]
    ep=endings['pairs']
    p=example['pairs'][0]
    notes['15']=dict(title='震荡波的价值要追踪到第几战？',
        text=f"震荡波用两点能量同时施加虚弱和易伤。先看能否在敌人攻击前摸到，再查打出后还剩多少能量。"
             f"首次地图击心估值，拿牌 {p['a']['estimate']['probability']:.1%}、跳过 {p['b']['estimate']['probability']:.1%}。"
             f"三个世界中，拿牌路线第三战后相对跳过的生命差却是 {third}。沿相同世界继续到终局，"
             f"拿震荡波 {counts(ep,'a')}/3 次击心胜利，跳过 {counts(ep,'b')}/3 次。"
             f"再看独立留出局面的首次选牌，{stage['matched']}/{hp['pairs']} 对通过三战路径与敌人核对。"
             f"拿首选牌有 {stage['higher']} 对多留血、{stage['equal']} 对持平、{stage['lower']} 对少留血，"
             f"{hp['reversal']} 对从第一战到第三战的优势方向发生反转。",
        caution='留出组比较各局模型首选新牌与跳过，未限定震荡波。行动、抽牌、消费与药水都能改变后续资源。相同估值只算一次，三对终局不足以估计胜率。',
        evidence=dict(three_combats=draft,terminal=ep,differences=gaps))
    for i,data in follow['rows'].items():
        index=int(i)
        exp=r['rows'][index]['experiment']
        check(data['observation']==trace['nodes'][index]['observation'] and
              data['a']==exp['a'] and data['b']==exp['b'])
        pairs=data['pairs']
        if i=='303':
            ev=notes[i]['evidence']
            check(data['worlds']==[x['seed'] for x in ev['pairs']+ev['holdout']['pairs']])
            for world,short in zip(pairs,ev['pairs']+ev['holdout']['pairs'],strict=True):
                for k in 'ab':
                    check(world[k]['terminal']=='VICTORY' and world[k]['cut'] is None and world[k]['won'])
            removed=[next((c['floor'] for c in p['a']['evidence'][2:] if not c['regret']),None) for p in pairs]
            check(removed.count(22)==5 and removed.count(31)==1)
            notes[i]['text']+='六条收下诅咒的路线中，五条到第 22 层就已移走悔恨，一条直到第 31 层才移走。把这六对原样继续推到终局，两边各六次击心胜利。首战生命差的方向并没有在这些样本里区分最终胜负。'
            notes[i]['evidence']['terminal']=data
            continue
        x=[p['a']['end']['hp']-p['b']['end']['hp'] for p in pairs]
        a=r['rows'][index]['description']['labels'][str(data['a'])]
        b=r['rows'][index]['description']['labels'][str(data['b'])]
        title,text={
            '347':('先抽牌再部署，还是先部署再消耗？',
                   '黑暗之拥让后面的消耗补回手牌。八条先战吼的分支后来也都打出了黑暗之拥。这次比较检验的是启动顺序，不能用来判断该不该拿这张能力牌。'),
            '356':('无惧疼痛要在消耗之前生效',
                   '此时投入能量，能让后续消耗同时提供格挡。若这回合已经安全，收益还要看下一次消耗能否赶在攻击前。比较立即部署与直接结束回合。'),
            '363':('为什么消耗四张牌后手里仍有五张？',
                   '回看 #347 和 #356 的能力。重振精神每张提供 5 点格挡，无惧疼痛再给 4 点，四张共 36 点。黑暗之拥补牌，手牌从 6 张变成 5 张。敌人当前显示减益，格挡未必用得上，继续看新抽的牌能否提前结束战斗。')
        }[i]
        if i=='347':
            check(all(any(v['action']=='Dark Embrace+' for v in p['b']['evidence']) for p in pairs))
        if i=='363':
            check(all(p['a']['evidence'][1]['block']==36 and p['a']['evidence'][0]['powers']['Feel No Pain']==4
                      and p['a']['evidence'][0]['powers']['Dark Embrace']==1 for p in pairs))
        notes[i]=dict(title=title,text=text+f" 实走「{a}」与「{b}」比较，战后生命更高 {sum(d>0 for d in x)} 对，"
                      f"持平 {x.count(0)} 对，更低 {sum(d<0 for d in x)} 对。",
                      caution='八对从该步骤单独出发。三个起点共享原局历史，不能把三组差值相加。战后治疗、生命上限和后续操作都会影响读数。',
                      evidence=data)
    from .transfer_notes import add
    add(notes,trace,r)
    from .draft_links import add as link_turns
    link_turns(notes)
    turns=notes['363']
    pairs=turns['evidence']['pairs']
    check(all(any(e['turn']==4 and e['action']=='Second Wind' for e in p['b']['evidence']) for p in pairs))
    def snapshot(side):
        events=side['evidence']
        def select(turn,action=None):
            return next(e for e in events if e['turn']==turn and (not action or e['action']==action))
        return [select(4,'结束回合')['block'],select(5,'Body Slam → Chosen #1')['block'],
                select(5,'结束回合')['block'],select(6)['hp'],side['end']['hp']]
    values=[snapshot(pairs[-1][k]) for k in 'ab']
    check(values==[[36,22,22,70,75],[36,4,4,64,70]])
    turns['turns']=values
    turns['text']+=(
        '\n八条先打击的分支也都在第四回合打出了重振精神。七对战后生命相同。要判断先后顺序是否重要，找两边开始拉开差距的那一回合。'
        '\n第八对第四回合结束时两边都有 36 格挡。第五回合，先重振精神的一边又打了一次重振精神，格挡从 4 增到 22，再接全身撞击。先打击的一边也打了全身撞击，出手时只有 4 格挡。'
        '第六回合开始相差 6 血，战后只差 5 血。换到别的牌组，先检查能否在需要防御的回合再次消耗、补牌并留出攻击的能量。这对后续动作不同，不能把全部差值归给第一张牌。')
    return notes


def standalone(notes):
    blocks=[]
    for i in sorted(notes,key=int):
        n=notes[i]
        more=''
        if 'intervals' in n:
            lines=''.join('<li>'+escape(line)+'</li>' for line in n['intervals'])
            more=(f"<h3>什么条件会改变选择？</h3><ul>{lines}</ul><p>{escape(n['exercise'])}</p>"
                  f"<h3>实际推演</h3><p>{escape(n['outcomes'])}</p><h3>换一局怎么判断？</h3><p>{escape(n['transfer'])}</p>")
        if 'routes' in n:
            more+='<h3>固定 43 血，四层后的地图决策</h3><p>'+escape(n['route_lesson'])+'</p>'
        details=escape(json.dumps(n['evidence'],ensure_ascii=False,indent=2))
        blocks.append(f"""<article id="s{i}"><small>第 {i} 步</small><h2>{escape(n['title'])}</h2>
<p>{escape(n['text']).replace(chr(10),'</p><p>')}</p>{more}<aside>{escape(n['caution'])}</aside>
<details><summary>查看逐对原始数据</summary><pre>{details}</pre></details></article>""")
    links=' '.join(f'<a href="#s{i}">#{i} {escape(notes[i]["title"])}</a>' for i in ['314','593','940','71','4','15','303','347','356','363'])
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SpireInsight · 策略笔记</title><style>body{{margin:2em auto;padding:0 5%;max-width:790px;background:#f3f6f3;color:#193532;font:17px/1.9 system-ui}}
article{{background:white;padding:5%;border-radius:16px;margin:22px 0}}aside,small,a,summary{{color:#066753}}a{{display:inline-block;margin-right:20px}}
small{{font-weight:700}}h2{{margin:0}}aside{{border-left:3px solid #d5b979;padding-left:16px;font-size:15px}}summary{{margin-top:16px;cursor:pointer}}
pre{{max-height:60vh;overflow:auto;font-size:13px}}</style><h1>SpireInsight · 策略笔记</h1>
<p>铁甲战士 A20H · 模型对局 42 · 本地真实推演。每个编号都能在对局复盘中定位。建议先读这十个问题。</p>
<nav>{links}</nav>{''.join(blocks)}</html>"""


if __name__=='__main__':
    output=batch.HERE.parent/'private'/'strategy-notebook.html'
    batch.atomic(output,standalone(lessons(*coach.load(batch.HERE))).encode())
    print(output)
