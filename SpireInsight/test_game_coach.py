"""Exercise message framing and node binding without a game, key or real endpoint."""
import base64
from io import StringIO
from queue import Queue
from types import SimpleNamespace
from threading import Event
import unittest
from unittest.mock import patch

from . import game_coach as g


class ChatTest(unittest.TestCase):
    def setUp(self):
        self.queue = Queue()
        self.s = g.Session(self.queue.put)
        self.owner = SimpleNamespace(stop=Event(),last={"adv":{"seq":1}})
        self.research = SimpleNamespace(TOOLS=[],context=lambda index:dict(index=index))
        self.enterContext(patch.object(g.coach_api,"config",return_value=(None,"test-key","mock")))
        self.request = self.enterContext(patch.object(g.coach_api,"_request",return_value={"content":"建议\nwait 2"}))
        self.bind()

    def bind(self):
        self.owner.rec = dict(decision=42,seq=1)
        self.s.bind(self.owner,self.owner.rec,lambda:self.research,"标题")
        self.queue.get(timeout=1)

    def test_history_clear_and_duplicate(self):
        msg=g.packet(1,1,"比较一下")
        self.s.receive(msg)
        line=self.queue.get(timeout=2)
        self.assertEqual(len(line.splitlines()),1)
        self.assertIn("建议\nwait 2",base64.b64decode(line.split()[-1]).decode())
        self.s.receive(msg)
        self.s.receive(g.packet(1,2,"为什么"))
        self.queue.get(timeout=2)
        self.assertEqual(self.request.call_count,2)
        self.assertEqual(len(self.request.call_args.args[1]["messages"]),4)
        self.bind()
        self.assertFalse(self.s.history)
        self.s.receive(g.packet(1,3,"过期"))
        self.assertEqual(self.request.call_count,2)

    def test_stale_during_call(self):
        def respond(settings,payload):
            self.bind()
            return dict(content="这条不能显示")
        self.request.side_effect=respond
        self.s.answer(self.s.active,1,"测试",[])
        self.assertTrue(self.queue.empty())
        self.assertFalse(self.s.history)
        self.assertFalse(self.s.busy)

    def test_serialized_tool_text_after_parallel_comparison(self):
        names = ['compare_actions','inspect_deck']
        self.research.TOOLS = [dict(function=dict(name=n)) for n in names]
        results = [dict(status='comparable',a=dict(label='打击'),b=dict(label='痛击'),
                        worlds_matched=2,horizon='next_turn',resources=dict(hp=dict(a=77,b=77))),
                   dict(status='comparable',total=11,upgraded=0)]
        self.research.call = lambda index,name,args:results[names.index(name)]
        self.request.side_effect = [
            dict(tool_calls=[dict(type='function',id=n,function=dict(name=n,arguments='{}')) for n in names]),
            dict(content='<｜DSML｜tool_calls><｜DSML｜invoke name="extra">hidden</｜DSML｜tool_calls>')]
        self.s.receive(g.packet(1,1,'为什么'))
        body = base64.b64decode(self.queue.get(timeout=2).split()[-1]).decode()
        self.assertTrue(body.startswith('本机核对'))
        for word in ('77 / 77','分不出','2 次请求','未自动重试'):
            self.assertIn(word,body)
        for word in ('hidden','DSML','invoke'):
            self.assertNotIn(word,body)
        self.assertEqual(self.request.call_count,2)
        self.assertFalse(self.s.history)
        self.assertNotIn('tools',self.request.call_args.args[1])

    def test_unavailable_and_rejected(self):
        self.owner.rec["_spire_played"]=True
        for line in ("@coach invalid","@coach 1 2 !!!",g.packet(1,2,"?")):
            self.s.receive(line)
        self.request.assert_not_called()
        self.assertFalse(self.s.busy)

    def test_evidence_independent_of_model(self):
        r=dict(status='comparable',a=dict(label='防御'),b=dict(label='打击'),
               worlds_matched=2,horizon='next_turn',
               resources=dict(hp=dict(a=71,b=71),enemy_hp=dict(a=32,b=23)))
        line=g.evidence(dict(name='compare_actions',result=r))
        self.assertIn('2 对模拟',line)
        self.assertIn('敌方 32 / 23',line)
        r['status']='insufficient'
        self.assertNotIn('71',g.evidence(dict(name='compare_actions',result=r)))

    def test_protocol_filter(self):
        class Link:
            def send(self,cmd):
                self.last=cmd
        class Advisor:
            recommend=played=mode=lost=close=lambda self:None
        agent=SimpleNamespace(Link=Link)
        fake=SimpleNamespace(agent=agent)
        with patch.dict("sys.modules",sts_bridge=fake):
            session=g.install(Link,Advisor)
        link=Link()
        link.inbox=Queue()
        transcript=g.packet(1,1,"不应进入游戏记录")+'\n{"in_game":true}\n'
        with patch.object(g.sys,"stdin",StringIO(transcript)),patch.object(session,"receive") as consume:
            link._read()
        consume.assert_called_once()
        self.assertEqual(link.inbox.get_nowait()[1],'{"in_game":true}\n')
        self.assertEqual(link.inbox.get_nowait()[1],"")
        link.send("state")
        self.assertEqual(link.last,"state")


class JavaPanelTest(unittest.TestCase):
    def test_java8_shortcuts(self):
        import os
        import subprocess
        from tempfile import TemporaryDirectory
        from . import steam_setup as setup
        if not (setup.DEST/'game.json').exists():
            self.skipTest('no Steam build')
        cfg=setup.paths()
        jars=[str(cfg[k]) for k in ('game_jar','basemod','communicationmod','modthespire')]
        if not all(os.path.isfile(p) for p in jars):
            self.skipTest('Steam build not available')
        with TemporaryDirectory(dir=setup.PRIVATE) as work:
            command=[cfg['java'],'-jar',setup.PRIVATE/'ecj.jar','-nowarn','-proc:none',
                     '-source','8','-target','8','-encoding','UTF-8','-cp',os.pathsep.join(jars),
                     '-d',work,setup.ROOT/'SpireInsight/CoachInput.java',setup.ROOT/'SpireInsight/CoachPanel.java',
                     setup.ROOT/'SpireInsight/CoachInputCheck.java',setup.ROOT/'SpireInsight/CoachPanelCheck.java']
            subprocess.run(command,check=True,timeout=35)
            subprocess.run([cfg['java'],'-Djava.awt.headless=true','-cp',os.pathsep.join([work]+jars),
                            'selfsts.bridge.CoachPanelCheck'],check=True,timeout=25)
