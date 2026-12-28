import unittest
from unittest.mock import patch

from . import live_explain as why


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.gs={'class':'IRONCLAD','selfsts':{'language':'ZHS'},'current_hp':45,'max_hp':75,
                 'screen_state':{'rest_options':['rest','smith']}}
        self.rec=dict(kind='CAMPFIRE',top=207,options=[
            dict(action=207,input='opt 0',label='休息',p=.6),
            dict(action=208,input='opt 1',label='升级',p=.4)])

    def test_available_rest_actions_and_locale(self):
        cues=why.explain(None,None,self.gs,self.rec,[])
        self.assertIn('差 30',cues[0][1])
        self.assertIn('放弃',cues[1][1])
        self.assertIn('20 个百分点',cues[2][1])
        self.gs['screen_state']['rest_options']=['rest','recall']
        self.assertNotIn('升级',why.outside(self.gs,self.rec)[1])
        self.gs['selfsts']['language']='ENG'
        self.assertEqual([],why.explain(None,None,self.gs,self.rec,[]))

    def test_visible_route_and_reward(self):
        self.gs.update(screen_state={'next_nodes':[dict(x=2,y=0,symbol='M')]},
                       map=[dict(x=2,y=0,children=[dict(x=3,y=1)]),dict(x=3,y=1,symbol='R')])
        self.assertIn('1 步到营火',why.outside(self.gs,dict(self.rec,kind='MAP'))[1])
        self.gs.update(screen_state={'cards':[dict(id='Sever Soul')]},deck=[])
        self.assertIn('消耗',why._reward(self.gs,'pick choice 0')[0])
        self.assertEqual([],why._reward(self.gs,'discard_potion 0'))
        self.assertIn('抽牌密度',why._reward(self.gs,'skip')[0])

    def test_refresh_is_idempotent_and_explanation_failure_keeps_original(self):
        original=self.rec
        class Advisor:
            net=planner=None
            def _recommend(self,*args):
                return dict(original,lines=[[['休息','adv']]])
            def _lines(self,rec):
                return [[['休息','adv']]]
            def log(self,text):
                pass
        why.install(Advisor)
        why.install(Advisor)
        obj=Advisor()
        args=(None,self.gs,'CAMPFIRE',[],None,None)
        result=obj._recommend(*args)
        self.assertEqual(result['lines'],obj._lines(result))
        self.assertEqual(len(result['lines']),4)
        with patch.object(why,'explain',side_effect=ValueError):
            self.assertEqual(obj._recommend(*args)['lines'],[[['休息','adv']]])
        obj.planner=object()
        self.assertNotIn('explanation',obj._recommend(*args))
