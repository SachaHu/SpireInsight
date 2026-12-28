"""Join only explicitly linked Steam observations and independently replayed campfire snapshots."""
import argparse
from html import escape
import json
from pathlib import Path
from datetime import datetime, timezone
from . import capture, capture_steam, journal_view
from .steam_setup import DEST

HOME=DEST/'steam-advisor'


def campfire(path, events, filename, runtime):
    bundle=capture_steam.import_session(path,runtime)
    node=bundle['node']
    ref=node.get('record') or {}
    seq=ref.get('seq')
    if (ref.get('journal')!=filename or type(seq) is not int or not 1<=seq<=len(events)
            or events[0]['source_kind']!=bundle['source']['kind']):
        raise ValueError('来源或记录编号不匹配')
    row=events[seq-1]
    matches=[e for e in events if e['event']=='action' and e.get('decision_seq')==seq]
    chosen=node['player_action']
    if (row.get('kind')!='CAMPFIRE' or row['event']!='decision' or row['decision']!=node['decision']
            or row['top']!=node['policy']['preferred'] or len(matches)!=1
            or matches[0].get('ambiguity') or matches[0].get('merged')
            or any(matches[0][k]!=chosen[k] for k in ('action','input'))
            or any(row['visible'][k]!=node['state'][f] for k,f in
                   [('current_hp','hp'),('max_hp','max_hp'),('floor','floor'),('act','act')])):
        raise ValueError('建议、推定操作或当时资源不一致')
    game=node['game_state']
    visible=row['visible']
    if ([(c['id'],c.get('upgrades',0)) for c in visible['deck']]!=[(c[0],c[1]) for c in game['deck']]
            or [[r['id'],r.get('counter',0)] for r in visible['relics']]!=game['relics']
            or [p['id'] for p in visible['potions']]!=game['potions']
            or visible.get('map_node')!=game['map_node']):
        raise ValueError('日志与重放包的牌组、遗物、药水或地图不符')
    ep,recheck=capture.replay(bundle,node['id'],runtime)
    state=node['state']
    current=state['hp']
    max_hp=state['max_hp']
    policy=node['policy']
    actions=sorted(policy['candidates'],key=lambda r:-r['probability'])
    observed=chosen['action']
    alt=next((r['action'] for r in actions if r['action']!=observed),None)
    # Fixed policy worlds independent of the recorded future. Check both copies from the same root.
    probes=[]
    for hp in sorted({max(1,current//2),max(1,current-10),min(max_hp,current+10),max_hp}-{current}):
        edited=capture.intervene(ep,runtime,hp,70001,None,1)
        probes.append(dict(hp=hp,preferred=edited['modified_policy']['preferred'],
                           unchanged=edited['original_unchanged'],policy=edited['modified_policy']))
    pairs=[]
    if alt is not None and observed in state['mask']:
        for world in (70001,70002,70003,70004):
            copy=ep.copy()
            copy.determinize(world)
            if capture.live_observation_digest(copy)!=node['observation_digest']:
                raise ValueError('重采样改变了可见局面')
            pair=dict(world=world)
            for key,a in [('a',observed),('b',alt)]:
                branch=copy.copy()
                result=capture.continue_policy(branch,runtime,a,16)
                if result['stop']=='step_limit':
                    end=capture.state_summary(branch)
                    result.update(act=end['act'],kind=end['kind'],max_hp=end['max_hp'],deck_size=len(end['deck']))
                pair[key]=result
            pairs.append(pair)
    capture.replay(bundle,node['id'],runtime)
    return dict(seq=seq,hp=current,maximum=max_hp,observed=observed,alternative=alt,
                preference=policy['preferred'],error=recheck['maximum_error'],probes=probes,pairs=pairs,
                labels={o['action']:o.get('label') or o['input'] for o in row['options']})


def section(result):
    def name(action):
        return escape(str(result['labels'].get(action,action)))
    def endpoint(v):
        if v['stop']!='step_limit':
            return escape(str(v['terminal'] or v['stop']))
        return f"第 {v['act']} 幕 {v['floor']} 层，生命 {v['hp']}/{v['max_hp']}，牌组 {v['deck_size']} 张"
    conditions='，'.join(f"{p['hp']} 血选 {name(p['preferred'])}" for p in result['probes'])
    worlds=''.join(f"<li>世界 {p['world']}　实走分支 {endpoint(p['a'])}　替代分支 {endpoint(p['b'])}</li>"
                   for p in result['pairs'])
    compared=(f"<p>替代动作 {name(result['alternative'])}。两侧在同一重采样世界强制首步，后续由模型行动。"
              "下列为 16 步上限或更早停止的读数，可能不在同一房间或回合，不能直接相减或视为胜率。</p>"
              f"<ul>{worlds}</ul>") if worlds else "<p>没有可比较的模型内动作对。</p>"
    data=escape(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    return (f"<h3><a href='#event-{result['seq']}'>篝火记录 {result['seq']}</a> · 同版本独立重放已核对</h3>"
            f"<p>当前 {result['hp']}/{result['maximum']} 血，推定选择 {name(result['observed'])}，"
            f"策略首选 {name(result['preference'])}。只改生命后的首选为 {conditions or '无其他生命值'}。"
            "离散测试只能定位变化范围。</p>"+compared+
            f"<details><summary>重放误差、干预偏好和每步动作编号</summary><pre>{data}</pre></details>")


def generate(path, captures, runtime, decision=None):
    from . import steam_branches
    events,warnings=journal_view.read_journal(path)
    sections=[]
    for p in sorted(captures.glob('*.json')) if decision is None else []:
        try:
            if p.stat().st_size>steam_branches.MAX_BYTES:
                raise ValueError('篝火快照超过大小限制')
            ref=json.loads(p.read_bytes())['node'].get('record') or {}
            if ref.get('journal')!=path.name:
                continue
            sections.append(section(campfire(p,events,path.name,runtime)))
        except (ValueError,KeyError,TypeError,RuntimeError,OSError,IndexError) as exc:
            warnings.append('篝火证据无法核对，已排除 · '+str(exc)[:180])
    html=journal_view.render(events,warnings)
    body='' if decision is not None else '<h2>篝火条件实验</h2>'+(''.join(sections) or '<p>没有可独立重放的关联篝火，未使用示例代替。</p>')
    more=steam_branches.render(path,events,runtime,decision)
    return html.replace('</main>',body+'<h2>其他分歧的双分支重放</h2>'+more+'</main>')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--journal',type=Path)
    parser.add_argument('--open',action='store_true')
    parser.add_argument('--decision',type=int,help='只重放指定序号的非篝火分歧')
    args=parser.parse_args()
    path=args.journal or max((HOME/'records').glob('*.ndjson'),key=lambda p:p.stat().st_mtime_ns,default=None)
    if path is None:
        parser.exit(2,'暂无本机建议记录，请在游戏内手动完成一次普通局决策后再试。\n')
    path=path.resolve()
    output=HOME/'reports'/(path.stem+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')+'.html')
    output.parent.mkdir(exist_ok=True)
    # Keep a readable summary even if an isolated simulator hangs or exits unexpectedly.
    events,warnings=journal_view.read_journal(path)
    summary=output.with_suffix('.summary.html')
    with summary.open('x',encoding='utf8') as f:
        f.write(journal_view.render(events,warnings))
    print(summary,flush=True)
    import subprocess,sys
    cmd=[sys.executable,'-X','utf8','-m','SpireInsight.steam_review','--worker',str(path),str(output)]
    if args.decision is not None:
        cmd.append(str(args.decision))
    try:
        subprocess.run(cmd,cwd=DEST.parent.parent,check=True,timeout=180)
    except (subprocess.SubprocessError,OSError):
        print('推演进程中断或超时，仅保留建议摘要。')
        output=summary
    print(output)
    if args.open:
        import webbrowser
        webbrowser.open(output.as_uri())


def _worker(args):
    path,output=map(Path,args[:2])
    if output.resolve().parent!=(HOME/'reports').resolve() or output.suffix!='.html':
        raise ValueError('Invalid report destination')
    runtime=capture.Runtime(DEST,DEST/'models/pi3c10')
    if runtime.versions['engine']!=capture_steam.STEAM_ENGINE:
        raise ValueError('请使用纯建议版独立解释器')
    html=generate(path,HOME/'captures',runtime,int(args[2]) if len(args)>2 else None)
    with output.open('x',encoding='utf8') as f:
        f.write(html)


if __name__=='__main__':
    import sys
    if sys.argv[1:2]==['--worker']:
        _worker(sys.argv[2:])
    else:
        main()
