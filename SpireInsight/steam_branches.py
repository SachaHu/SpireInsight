"""Private, replayable disagreement packets. Never include the recovery payload in HTML."""
import gzip
import hashlib
from html import escape
from functools import cache
from io import BytesIO
import zlib
import json
from . import capture, capture_steam

LIMIT=12
WORLDS=2
MAX_BYTES=8*1024*1024


@cache
def schema():
    from sts_env import VecEnv
    return VecEnv(1,num_threads=1).schema()


def compare_wire(ep,runtime,visible):
    obs=ep.observation()
    sc=schema()
    vocab=runtime.native.vocab_names()
    def stat(key):
        return int(obs['scalars'][0,sc.col('scalars',key)])
    def same(field,left,right):
        if left!=right:
            raise ValueError('可见字段不匹配 · '+field)
    same('class',visible.get('class'),'IRONCLAD')
    same('gold',visible.get('gold'),stat('gold'))
    same('deck',[(c['id'],c['upgrades']) for c in visible['deck']],
         [(c['id'],c['upgrades']) for c in ep.deck()])
    same('relics',[(c['id'],c['counter']) for c in visible['relics']],
         [(vocab['relic'][int(r[0])-1],int(r[1])) for r in obs['relics'][0] if r[0]])
    same('potions',[c['id'] for c in visible['potions']],
         [vocab['potion'][int(r[1])-1] if r[1] else 'Potion Slot' for r in obs['potions'][0] if r[0]])
    if visible.get('combat'):
        combat=visible['combat']
        same('turn',combat.get('turn'),stat('turn'))
        for name in ['energy','block']:
            same(name,combat['player'][name],stat(name))
        same('hand',[(c['id'],c['upgrades']) for c in combat['hand']],
             [(vocab['card'][int(c[0])-1],int(c[4])) for c in obs['cards'][0]
              if c[0] and sc.enums['loc'][int(c[1])]=='HAND'])
        same('monsters',[(m['id'],m['current_hp'],m['max_hp'],m['block']) for m in combat['monsters']],
             [(vocab['monster'][int(m[0])-1],int(m[3]),int(m[4]),int(m[5])) for m in obs['monsters'][0] if m[0]])


def digest(item):
    return hashlib.sha256(json.dumps(item,ensure_ascii=False,sort_keys=True,allow_nan=False).encode()).hexdigest()


def remember(obj,sh,decision):
    runtime=getattr(obj,'_spireinsight_runtime',None)
    if runtime is None:
        return None
    from sts_bridge import estimate
    snap=estimate.snapshot(sh,sh.rng_sets)
    return dict(runtime=runtime.versions,visible=digest(decision),
                legal=[list(pair) for pair in sh.env.engine_actions()],
                recipe=dict(format=capture_steam.STEAM_RECOVERY,config=sh.cfg,seed=sh.seed_u64,
                            action_count=len(sh.actions),rng_fix=runtime.native.rng_fix(),snapshot=snap))


def save(journal,seq,action,engine_input,packet):
    folder=journal.path.with_suffix('.branches')
    folder.mkdir(exist_ok=True)
    data=dict(packet,seq=seq,source_kind=journal.source_kind,journal=journal.path.name,
              action=action,input=engine_input)
    payload=gzip.compress(json.dumps(data,ensure_ascii=False,allow_nan=False).encode(),compresslevel=1,mtime=0)
    with (folder/f'{seq}.json.gz').open('xb') as stream:
        stream.write(payload)
    return hashlib.sha256(payload).hexdigest()


def verify(path,events,action,runtime):
    seq=action.get('decision_seq')
    if (type(seq) is not int or not 0<seq<len(events) or action.get('agrees') is not False
            or action.get('merged') or action.get('ambiguity')):
        raise ValueError('分歧关联无效')
    with (path.with_suffix('.branches')/f'{seq}.json.gz').open('rb') as f:
        payload=f.read(MAX_BYTES+1)
    if len(payload)>MAX_BYTES:
        raise ValueError('快照过大')
    if hashlib.sha256(payload).hexdigest()!=action['branch_digest']:
        raise ValueError('分歧快照校验失败')
    with gzip.GzipFile(fileobj=BytesIO(payload)) as stream:
        raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:
        raise ValueError('快照解压后过大')
    data=json.loads(raw)
    if len(data['recipe']['snapshot']['actions'])>10000:
        raise ValueError('输入前缀超限')
    row=events[seq-1]
    if (data['seq']!=seq or data['journal']!=path.name or data['source_kind']!=events[0]['source_kind']
            or data['action']!=action['action'] or data['input']!=action['input']
            or row['event']!='decision' or data['visible']!=digest(row['visible'])):
        raise ValueError('分歧快照不属于本次记录')
    capture.validate_versions(data['runtime'],runtime)
    ep=capture_steam.restore(runtime,data['recipe'])
    if (capture.live_observation_digest(ep)!=data['recipe']['snapshot']['obs']
            or [list(pair) for pair in ep.engine_actions()]!=data['legal']):
        raise ValueError('镜像或动作表有差异')
    state=capture.state_summary(ep)
    compare_wire(ep,runtime,row['visible'])
    for observed,field in [('act','act'),('floor','floor'),('current_hp','hp'),('max_hp','max_hp')]:
        if row['visible'].get(observed)!=state[field]:
            raise ValueError('原局与镜像的资源不符')
    commands=dict(ep.engine_actions())
    suggested=next((x for x in row['options'] if x['action']==row['top']),None)
    a,b=data['action'],row['top']
    if (not suggested or a==b or a not in state['mask'] or b not in state['mask']
            or commands.get(a)!=data['input'] or commands.get(b)!=suggested['input']):
        raise ValueError('首步超出可验证的动作集合')
    policy=runtime.policy(ep)
    if not row['free_kill'] and policy['preferred']!=b:
        raise ValueError('策略首选无法重现')
    from sts_bridge.winif import world_seeds
    pairs=[]
    for seed in world_seeds(231571,seq,WORLDS):
        world=ep.copy()
        world.determinize(seed)
        if capture.live_observation_digest(world)!=data['recipe']['snapshot']['obs']:
            raise ValueError('重采样改变了可见局面')
        pair={'world':str(seed)}
        for key,move in [('played',a),('suggested',b)]:
            branch=world.copy()
            outcome=capture.continue_policy(branch,runtime,move,LIMIT)
            if outcome['stop']=='step_limit':
                end=capture.state_summary(branch)
                outcome.update(kind=end['kind'],act=end['act'],max_hp=end['max_hp'],deck=len(end['deck']))
            pair[key]=outcome
        pairs.append(pair)
    return dict(seq=seq,played=action.get('label') or data['input'],
                suggested=suggested.get('label') or suggested['input'],policy=policy,
                override=bool(row['free_kill']),pairs=pairs)


def describe(result):
    def end(v):
        return (f"第 {v['act']} 幕 {v['floor']} 层，生命 {v['hp']}/{v['max_hp']}，牌组 {v['deck']} 张"
                if v['stop']=='step_limit' else escape(str(v['terminal'] or v['stop'])))
    seq=result['seq']
    evidence=escape(json.dumps(result,ensure_ascii=False,indent=2))
    rows=''.join(f"<li>世界 {pair['world']}　推定操作后 {end(pair['played'])}　建议后 {end(pair['suggested'])}</li>"
                 for pair in result['pairs'])
    basis='斩杀覆盖按原日志显示，未独立重算规则。' if result['override'] else '已重算策略首选。'
    return (f"<details><summary><a href='#event-{seq}'>记录 {seq}</a>　推定操作 {escape(str(result['played']))}"
            f"　对比建议 {escape(str(result['suggested']))}</summary><p>{basis}</p><ul>{rows}</ul>"
            f"<details><summary>动作编号与重采样结果</summary><pre>{evidence}</pre></details></details>")


def render(path,events,runtime,only=None):
    selected=[e for e in events if e['event']=='action' and e.get('branch_digest')
              and (only is None or e.get('decision_seq')==only)]
    if not selected:
        return '<p>没有符合条件的可重放分歧快照。</p>'
    sections=[]
    for action in selected[:12]:
        try:
            sections.append(describe(verify(path,events,action,runtime)))
        except (ValueError,KeyError,IndexError,TypeError,OSError,RuntimeError,EOFError,zlib.error) as exc:
            sections.append('<p>本条分歧未能独立复现，已排除。'+escape(str(exc)[:150])+'</p>')
    return (f'<p>本次选中 {len(selected)} 份快照，处理前 {len(sections)} 份。对于每份，固定不同首步，其余沿用本地策略。'
            f'每对共享一个新世界，至多 {LIMIT} 步。核对了镜像摘要、动作表、牌组、资源及有记录的战斗手牌和敌方生命。'
            '路线候选、商店物品等依赖采集时同步。终点可能不同，不能仅凭血量判断优劣。更多记录可用 --decision 指定序号。</p>'
            +''.join(sections))
