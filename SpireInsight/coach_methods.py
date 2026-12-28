"""Select short, trusted research instructions. No model-controlled file paths."""
import re
from collections import Counter

METHODS = {
    'comparison': (
        '玩家点名两手时先直接比较这两手。若首选是第三手，再用一次比较将它连到其中一手。'
        '同一对不要反向重测。看逐对方向与样本数；均值相同可能是反向结果抵消。'
        '不可比时先说缺口。只说测到的指标，不能推成完全等价。'
        '若有可行替代，明确在什么目标下值得选它。'),
    'sequence': (
        '轨迹只说明模拟实际选了哪张。首手后可选牌见 playable_after_opening，'
        '不能把一次续打写成“只能”或“必须”。区分中途剩余能量与回合结束时的资源。'
        '先看模拟轨迹 trace。按 columns 读每一步，complete 为假时只知道前缀，'
        'samples 表示相同路径出现次数，不同路径不能拼接。先比较出牌顺序、攻击目标、能量和格挡，'
        '联系当前敌人意图说明威胁如何变化。区分“都打了”和“必须先打”：'
        'shared_cards 中的共同用牌本身解释不了顺序。'
        '看不到的伤害、击杀原因、后续抽牌或状态不要补全；空字段不表示零。'
        '先对照存活敌人数，再看同阵容的敌方剩血。保血却多留敌人时讲清交换；'
        '己方同血但备选让敌方剩血更少时主动指出，不能为了支持首选省略反例。'
        '一方当回合结束战斗时只比结束时机。若共同出牌，比较目标分配与先后，勿推成同样效果。'),
    'block': (
        '格挡问题优先测试玩家指定点，问何时改变则用 scan_block 搜索反例。只改模型输入，动作集合不变。'
        '报告实测点与首选，分别核对卡牌和目标变化。若只是偏好翻转，不声称实战省血、唯一临界点或模型内部原因。'),
    'campfire': (
        '先区分当前策略首选和战后资源。玩家问什么时候改主意时，'
        '只在允许的生命范围试算。单点不能概括整个区间，扫描不假设单调。'
        '预升级干预只能检验模型对已有升级的敏感性，不能代替实际升级收益。'),
    'deck': (
        '从可见牌组核对张数和升级。牌组中有某张牌，不能据此断定在手中、下一抽出现或本战会打出。'),
    'limited': '当前没有可用的分支推演，明确区分可见事实与打法猜测，不能声称做过模拟。',
}


def available_tools(public, tools):
    """Replay advertises a superset. Enforce the node flags at the API boundary too."""
    def allowed(name):
        if name == 'compare_actions':
            return public.get('can_compare', True)
        if name in ('probe_hp','scan_hp','probe_upgrade'):
            if not public.get('can_probe_hp',True):
                return False
            if name=='probe_upgrade' and not public.get('upgradeable_cards'):
                return False
        return True
    return [t for t in tools if allowed(t['function']['name'])]


def model_result(result, question):
    """Prefer verified routes over ambiguous intermediate numbers for outcome questions."""
    trace = result.get('trace')
    if not trace or any(w in question for w in ('逐步','每步','过程','能量','费用','格挡','中途','每张','打完','变化')):
        return result
    groups = [g for side in ('a','b') for g in trace.get(side,[])]
    if not groups or not all(g.get('route') for g in groups):
        return result
    def compact(group):
        row = {k:v for k,v in group.items() if k!='steps'}
        block = group['steps'][-1][3]
        if block is not None:
            row['末张牌打出后格挡'] = block
        return row
    view = {s:[compact(g) for g in trace[s]] for s in ('a','b')}
    if 'shared_cards' in trace:
        view['shared_cards'] = trace['shared_cards']
    view['scope'] = 'route为完整模拟出牌，编号沿用初始敌阵。playable_after_opening仅为首手后可选牌名。'
    return dict(result,trace=view)


def comparison_facts(result, public):
    """Only derive route-level facts when every matched world follows that route."""
    if result.get('status')!='comparable' or result.get('horizon')!='next_turn':
        return {}
    n = result.get('worlds_matched')
    trace = result.get('trace',{})
    if not n or any(len(trace.get(s,[]))!=1 for s in ('a','b')):
        return {}
    routes = [trace[s][0] for s in ('a','b')]
    if not all(g.get('route') and g.get('complete') and g.get('pairs')==list(range(1,n+1))
               for g in routes):
        return {}
    resources = result['resources']
    facts = {s.upper()+'起手与实测路线':result[s]['label']+' ｜ '+g['route']
             for s,g in zip(('a','b'),routes)}
    for key,label in [('hp','我方生命'),('enemies_alive','存活敌人数'),('enemy_hp','敌方总生命')]:
        row = resources.get(key)
        if not row:
            continue
        if row['equal']==n:
            facts[label] = f"每对相同，平均{row['a']}"
        elif row['a_higher']==n or row['b_higher']==n:
            higher = row['a_higher']==n
            best = 'a' if higher==(key=='hp') else 'b'
            change = '多留' if key=='hp' else '少留'
            facts[label] = f"每对均为先{result[best]['label']}让{label}更{'高' if key=='hp' else '低'}，平均{change}{abs(row['a_minus_b'])}"
        else:
            facts[label] = f"逐对有差异，A更高{row['a_higher']}对，B更高{row['b_higher']}对，持平{row['equal']}对"
    cards = [sorted(step[0] for step in g['steps']) for g in routes]
    facts['显示牌名及出现次数'] = '相同，核对顺序和目标' if cards[0]==cards[1] else '不同，不能只归因于顺序'
    if cards[0]==cards[1]:
        plays = [[(step[0],step[1]) for step in g['steps']] for g in routes]
        if Counter(plays[0])!=Counter(plays[1]):
            facts['对照边界'] = '牌与目标的分配改变，不能把结果差异归给出牌先后。'
        elif plays[0]!=plays[1]:
            facts['对照边界'] = '可见牌名与目标分配相同，顺序不同。'
            if all(resources.get(k,{}).get('equal')==n for k in ('hp','enemies_alive','enemy_hp')):
                facts['对照边界'] += '换序后每对双方生命和存活敌人数均相同，不支持必须先打某张。'
    foes = public.get('combat',{}).get('monsters',[])
    for m in foes:
        slot = str(m['slot'])
        ends = [slot in g['next_turn']['surviving_original_hp'] for g in routes]
        if str(m.get('intent','')).startswith('ATTACK'):
            facts[f'{slot}号本回合攻击者'] = dict(zip(('A下回合','B下回合'),
                ['仍在' if alive else '已退场' for alive in ends]))
    return facts


def conflicts_with_choices(answer, evidence):
    """A narrow guard for an explicit forced continuation after a named opening."""
    choices = {}
    if not evidence or any(t['name']!='compare_actions' for t in evidence):
        return False
    for item in evidence:
        result = item['result']
        if result.get('status')!='comparable' or not result.get('trace'):
            return False
        for side in ('a','b'):
            for group in result['trace'].get(side,[]):
                if not group.get('steps'):
                    return False
                first = group['steps'][0][0]
                choices.setdefault(first,[]).append(set(group.get('playable_after_opening',[])))
    for first, options in choices.items():
        if not all(len(o)>1 for o in options):
            continue
        claim = r'(?:^|[，。；：、\s])(?:先打|先)?'+re.escape(first)+r'(?:先手|起手|之后|后)?(?:就)?只能(?:接着打|接|再打|打)'
        if re.search(claim,answer):
            return True
    return False


def conclusion(evidence, *, final=True):
    """Supplement only with fixed guidance selected by structured evidence."""
    tips = ['工具阶段已结束。只根据已有数据给出简短中文结论。' if final
            else '已有一项结果。仅在缺少关键对照时再查一次，否则直接解释。']
    for item in evidence:
        result = item['result']
        if result.get('status')!='comparable':
            tips.append('未对齐或报错的实验不能支撑结论。')
        elif item['name']=='probe_upgrade':
            tips.append('预升级前后生命相同；配对组数不是血量点数。')
        elif item['name'] in ('scan_block','probe_block'):
            tips.append('只改了策略输入，未执行新打法。逐点区分出牌和目标变化，不外推未测点。')
        elif item['name']=='compare_actions':
            if 'same_turn_winner' in result:
                tips.append('战后和下回合不是同一边界，不比较生命差。')
            trace=result.get('trace',{})
            if any(g.get('route') for s in ('a','b') for g in trace.get(s,[])):
                tips.append('逐条核对 route，写清每张攻击牌打几号、下回合谁还活着。不能让已退场的敌人继续行动。'
                            '当前意图只管本回合。不要续写下回合抽牌、攻击或未测打法。')
            if any(len(g.get('playable_after_opening',[]))>1 for s in ('a','b') for g in trace.get(s,[])):
                tips.append('模拟续打勿断言唯一。写“模拟接了”，绝不写“只能接”。')
            resources=result.get('resources',{})
            alive=resources.get('enemies_alive',{})
            enemy=resources.get('enemy_hp',{})
            if enemy.get('a')!=enemy.get('b'):
                tips.append('点明哪条线让敌方平均少几血，解释攻击分配的差异，勿称等价。')
            if alive.get('a')!=alive.get('b'):
                tips.append('对比玩家生命和存活敌人数，若保血却多留敌人，量化取舍。末步格挡为空时，'
                            '只说打了几张防御，禁止把中途格挡当最终数值。')
            hp = result.get('hp_direction_counts') or result.get('resources',{}).get('hp',{})
            if hp.get('a_higher') and hp.get('b_higher'):
                tips.append('逐对方向相反，报告反例，不能用均值覆盖。')
            elif hp.get('equal') and hp['equal']==result.get('worlds_matched'):
                tips.append('每对玩家都同血，无人省血。禁止假设某一手能省血。')
                if trace.get('shared_cards') and enemy.get('equal')==hp['equal']:
                    tips.append('点名共同牌，说明都用了不代表应先打。只在核对到攻击者退场或格挡差时报告对应事实，不凭同血推断原因。')
    if any(t['result'].get('trace') for t in evidence):
        tips.append('route已经包含第一张牌，不重复起手。按本地核对中的对照边界区分攻击分配和顺序，'
                    '有反例就明确指出，结论不能与反例矛盾。优先回答点名的对照，'
                    '补测路线没有新增取舍就省略。敌方剩血越低越好，不换算为造成的伤害。'
                    '纯文本一段，最多四句。只引用给出的数字和终点差值。敌方剩血差不是溢出伤害，'
                    '不得编造溢伤、眩晕、易伤等未测效果。相同终点合并说一次，不追加猜测或标签。')
    return ''.join(dict.fromkeys(tips))


def select(public, question, tools):
    """Gate advice on actual available tools, including replay capability flags."""
    available = {t['function']['name'] for t in tools}
    skills = []
    if 'compare_actions' in available and public.get('can_compare', True):
        skills.append('comparison')
        if public.get('combat') and public.get('kind') == 'COMBAT_TURN':
            skills.append('sequence')
    else:
        skills.append('limited')
    if 'probe_block' in available and any(w in question for w in ('格挡','防御','改主意','条件','如果')):
        skills.append('block')
    if 'probe_hp' in available and public.get('can_probe_hp', True) and str(public.get('kind')).lower()=='campfire':
        skills.append('campfire')
    if 'inspect_deck' in available and any(w in question for w in ('牌组','卡组','抽牌','构筑','牌库')):
        skills.append('deck')
    return skills


def instructions(public, question, tools):
    return '\n'.join(METHODS[k] for k in select(public, question, tools))
