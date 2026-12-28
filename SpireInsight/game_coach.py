"""Explicit game questions over the existing child pipes, outside the game protocol."""
import base64
import sys
import threading
import time
from types import SimpleNamespace

from . import coach_api

PIPE = threading.Lock()


def write(line):
    with PIPE:
        sys.stdout.write(line + "\n")
        sys.stdout.flush()


def packet(node, request, text):
    data = base64.b64encode(text.encode("utf8")).decode("ascii")
    return f"@coach {node} {request} {data}"


def _sequence(trace, side):
    groups = trace.get(side, [])
    if len(groups) != 1 or not groups[0]['complete']:
        return None
    return _plays(groups[0]['steps'])


def _plays(steps):
    if not steps:
        return None
    return '→'.join(card + (f'({target}号)' if target else '') for card,target,*_ in steps)


def evidence(tool):
    """Render numbers from local results independently of model prose."""
    r = tool['result']
    if r.get('status') != 'comparable':
        return '此项未获得可比结果'
    if tool['name']=='compare_actions':
        a,b = r['a']['label'], r['b']['label']
        if 'same_turn_winner' in r:
            winner = r['same_turn_winner']
            other = 'b' if winner=='a' else 'a'
            text = (f"{r['worlds_with_same_turn_win']} 对模拟，先{r[winner]['label']}当回合取胜，"
                    f"先{r[other]['label']}进入下回合。终点不同，不直接比血量")
            first,second = (_sequence(r.get('trace',{}),s) for s in (winner,other))
            if first and second:
                text += f"。\n模拟顺序 · {first} / {second}"
            return text
        hp = r['resources']['hp']
        end = '下回合' if r['horizon']=='next_turn' else '战后'
        text = f"{r['worlds_matched']} 对模拟，{a} / {b}，{end}平均生命 {hp['a']} / {hp['b']}"
        enemy = r['resources'].get('enemy_hp')
        alive = r['resources'].get('enemies_alive')
        if alive and alive['a']!=alive['b']:
            text += f"，平均存活敌人数 {alive['a']} / {alive['b']}"
            if (hp['a']-hp['b'])*(alive['a']-alive['b'])>0:
                text += "。保留更多生命的一路也留下更多敌人"
        elif enemy and enemy['a']!=enemy['b']:
            text += f"，敌方 {enemy['a']} / {enemy['b']}"
            if hp['a']==hp['b']:
                text += f"。先{a if enemy['a']<enemy['b'] else b}让敌人平均少 {abs(enemy['a']-enemy['b'])} 血"
        elif alive and not enemy and r['horizon']=='next_turn':
            text += "，敌阵不同，不直接比敌方血量"
        for key,title in [('potions','药水'),('max_hp','生命上限'),('gold','金币')]:
            resource = r['resources'].get(key)
            if resource and resource['a']!=resource['b']:
                text += f"，平均{title} {resource['a']} / {resource['b']}"
        if hp['a']==hp['b']:
            text += "。仅看平均生命，分不出哪种起手更好"
            if hp.get('a_higher') or hp.get('b_higher'):
                text += "，不同样本的差异相互抵消"
        trace = r.get('trace',{})
        left,right = (_sequence(trace,side) for side in ('a','b'))
        if left and right:
            text += f"。\n模拟顺序 · {left} / {right}"
            if hp.get('equal')==r['worlds_matched'] and r['horizon']=='next_turn':
                last = [trace[s][0]['steps'][-1] for s in ('a','b')]
                blocks = [step[3] for step in last if len(step)>3 and step[3] is not None]
                if len(blocks)==2 and blocks[0]!=blocks[1]:
                    text += f"。末次出牌后格挡 {blocks[0]} / {blocks[1]}，两组下回合生命都持平"
            common = trace.get('shared_cards')
            if common and hp['a']==hp['b']:
                text += f"。两路都打了{'、'.join(common)}，不能单凭这点解释先后"
        return text
    if tool['name']=='inspect_deck':
        return f"牌组 {r['total']} 张，已升级 {r['upgraded']} 张"
    if tool['name']=='scan_block':
        points = '，'.join(f"{p['block']} 格挡选{p['choice']['label']}" for p in r['points'])
        return f"只改策略输入，{points}。未推演实战掉血"
    field = '格挡' if r['field']=='block' else '生命'
    return (f"仅试算{field} {r['value_before']}→{r['value_after']}，"
            f"模型首选 {r['choice_before']['label']}→{r['choice_after']['label']}")


def evidence_text(tools):
    """Collapse only overlapping, identical per-sample observations from one node."""
    if len(tools)==2 and all(t['name']=='compare_actions' for t in tools):
        summary = _aligned_tie([t['result'] for t in tools])
        if summary:
            return summary
    return '；'.join(evidence(t) for t in tools) or '本轮未调用工具'


def _aligned_tie(results):
    lines, ending, common = {}, None, None
    for r in results:
        if r.get('status')!='comparable' or r.get('horizon')!='next_turn':
            return None
        trace = r.get('trace',{})
        if r.get('worlds_matched')!=2 or r['resources']['hp'].get('equal')!=2:
            return None
        for side in ('a','b'):
            label = _sequence(trace,side)
            if not label:
                return None
            group = trace[side][0]
            step = group['steps'][-1]
            if group.get('pairs')!=[1,2] or len(step)<4 or step[3] is None:
                return None
            action = r[side]['action']
            if not group.get('next_turn') or (action in lines and lines[action]!=group):
                return None
            if ending is not None and group['next_turn']!=ending:
                return None
            ending = group['next_turn']
            lines[action] = group
            cards = {s[0] for s in group['steps']}
            common = cards if common is None else common & cards
    if len(lines)!=3 or not common:
        return None
    hp = results[0]['resources']['hp']['a']
    if any(r['resources']['hp']['a']!=hp for r in results):
        return None
    # Do not collapse different potion counts, exit boundaries or enemy outcomes.
    for key in ('enemy_hp','potions','enemies_alive','gold','max_hp'):
        values = [r['resources'].get(key,{}) for r in results]
        if any(v.get('equal')!=2 for v in values) or values[0]['a']!=values[1]['a']:
            return None
    rows = [f"每项比较各 2 对，下回合平均生命均为 {hp}。三路都打了{'、'.join(sorted(common))}，这点解释不了先后。"]
    for group in lines.values():
        plays = _plays(group['steps'])
        rows.append(f"{plays}，末次出牌后 {group['steps'][-1][3]} 格挡")
    if all(len(g.get('playable_after_opening',[]))>1 for g in lines.values()):
        rows.append("三路首手后均有多种牌可选，以上仅为模拟选择。")
    if ending.get('block') is not None:
        survivors = '、'.join(f'{slot}号 {v} 血' for slot,v in ending.get('surviving_original_hp',{}).items())
        rows.append(f"下回合均为 {ending['block']} 格挡" + (f"，原敌阵存活者为{survivors}。" if survivors else "。"))
    rows.append("这些样本没显示生命优势，不能推断后续完全相同。")
    return '\n'.join(rows)


class Session:
    def __init__(self, send=write):
        self.lock = threading.Lock()
        self.send = send
        self.node = 0
        self.active = None
        self.busy = False
        self.history = []
        self.last_id = 0

    def clear(self, owner=None):
        with self.lock:
            if self.active and (owner is None or self.active.owner is owner):
                self.active = None
                self.history.clear()
                self.send(packet(0,0,'等待下一条建议'))

    def bind(self, owner, rec, build, title):
        with self.lock:
            self.node += 1
            self.active = SimpleNamespace(owner=owner,rec=rec,build=build,node=self.node)
            self.history.clear()
            self.last_id = 0
            self.send(packet(self.node,0,title))

    def current(self, item):
        return (item is self.active and item.owner.rec is item.rec
                and not item.owner.stop.is_set() and not item.rec.get('_spire_played')
                and item.owner.last and item.owner.last['adv']['seq']==item.rec['seq'])

    def receive(self,line):
        # Never let a question enter the game's message queue, journals or logs.
        try:
            if len(line)>5000:
                return
            tag,node,req,body = line.strip().split(' ')
            node,req = int(node),int(req)
            question = base64.b64decode(body,validate=True).decode('utf8').strip()
            if tag!='@coach' or not 1<=req<=2147483647 or not 0<len(question)<=800:
                return
        except (ValueError,UnicodeError):
            return
        with self.lock:
            item = self.active
            if not item or item.node!=node or not self.current(item):
                self.send(packet(node,req,'局面已变化，请在新建议出现后重新提问。'))
                return
            if req<=self.last_id:
                return
            self.last_id = req
            if self.busy:
                self.send(packet(node,req,'上一项分析还在收尾，请稍后再试。'))
                return
            self.busy = True
            history = list(self.history)
        threading.Thread(target=self.answer,args=(item,req,question,history),
                         name='spire-coach',daemon=True).start()

    def answer(self,item,req,question,history):
        def stale():
            with self.lock:
                return not self.current(item)
        body = None
        ok = False
        try:
            if stale():
                return
            coach_api.config()
            research = item.build()
            out = coach_api.consult(research,item.rec['decision'],question,history,stale)
            answer = out['answer'].replace('**','').replace('`','')
            facts = evidence_text(out['tools'])
            ok = not out.get('invalid')
            if ok:
                body = answer[:1600] + f"\n本机核对 · {facts}"
            else:
                body = f"本机核对 · {facts}\n{answer}未自动重试。"
            body += f"\n〔{out['requests']} 次请求〕"
        except coach_api.CoachError as exc:
            body = str(exc)
        except BaseException as exc:
            if not isinstance(exc,Exception) and type(exc).__name__!='PanicException':
                raise
            body = '无法核验当前局面或完成推演，本次不提供结论。'
        finally:
            with self.lock:
                self.busy = False
                if self.current(item) and body is not None:
                    if ok:
                        self.history = (history+[dict(role='user',content=question),
                                                 dict(role='assistant',content=answer[:1600])])[-4:]
                    self.send(packet(item.node,req,body))

    def snapshot(self, owner, rec, cfg, seed, snap, gs, cands, engine):
        if gs.get('class')!='IRONCLAD' or (gs.get('selfsts') or {}).get('language')!='ZHS':
            return

        def build():
            from .steam_tools import Research
            from sts_bridge import estimate
            # Rebuild in the question thread. Native episode objects cannot cross threads.
            mirror = estimate.Mirror(cfg,seed)
            mirror.sync(snap)
            ep = mirror.ep
            sh = SimpleNamespace(env=ep,observation=ep.observation,mask=lambda:ep.observation()['mask'][0])
            return Research(sh,owner.net,gs,rec,cands,engine)

        turn = (gs.get('combat_state') or {}).get('turn')
        title = f"第 {gs.get('floor','?')} 层" + (f" · 回合 {turn}" if turn else '')
        title += ' · ' + str(rec['options'][0]['label'])[:20]
        self.bind(owner,rec,build,title)


def install(link,advisor):
    """Install only in the real Steam worker, after the passive guard and journal."""
    from sts_bridge import agent
    session = Session()
    poll = agent.Link.send

    def locked_poll(self,command):
        with PIPE:
            return poll(self,command)

    def read(self):
        while True:
            try:
                line = sys.stdin.readline()
            except Exception:
                line = ''
            if line.startswith('@coach'):
                session.receive(line)
                continue
            self.inbox.put((time.monotonic(),line))
            if not line:
                return

    def invalidate(method):
        def wrapped(self,*args,**kwargs):
            session.clear(self)
            return method(self,*args,**kwargs)
        return wrapped

    agent.Link.send = locked_poll
    link._read = read
    advisor._spire_bind = staticmethod(session.snapshot)
    for name in ('recommend','played','mode','lost','close'):
        setattr(advisor,name,invalidate(getattr(advisor,name)))
    return session
