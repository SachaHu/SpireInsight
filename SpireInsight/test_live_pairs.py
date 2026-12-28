import sys
from types import SimpleNamespace
from threading import Event, Lock
import unittest
from unittest.mock import patch

from . import live_pairs as lp, live_explain, journal_view


def branch(hp=50, enemy=14, plays=None):
    end = dict(hp=hp, enemy=enemy, foes=[(1,0)], turn=2, room=1, kind=3,
               act=1, floor=1, potions=0, max_hp=80, gold=99, deck=10)
    return dict(stop='next_turn', path=[(1,1,1,(7,))], initial=[(1,0,20)], end=end, plays=plays)


def rows(a,b,probe=None):
    pair=dict(a=a,b=b,reason=lp._match(a,b,True))
    return dict(lp.summarize([pair,pair],['打击','痛击'],True,probe))


class PairTests(unittest.TestCase):
    def test_disadvantage_and_sequence(self):
        result=rows(branch(plays=['打击','痛击']),branch(enemy=11,plays=['痛击','打击']))
        self.assertIn('备选让敌少3血',result['取舍'])
        self.assertEqual('打击→痛击 / 痛击→打击',result['对比'])

    def test_same_plan_can_flip(self):
        result=rows(branch(plays=['打击','痛击']),branch(plays=['痛击','打击']),'格挡11，改选痛击')
        self.assertIn('持平',result['依据'])
        self.assertIn('改选',result['取舍'])

    def test_mixed_and_partial(self):
        pair=dict(a=branch(51),b=branch(49),reason=None)
        self.assertFalse(lp.summarize([pair],['甲','乙'],True,None))
        other=dict(a=branch(48),b=branch(49),reason=None)
        result=dict(lp.summarize([pair,other],['甲','乙'],True,None))
        self.assertIn('反向',result['取舍'])
        other['reason']='不同'
        self.assertFalse(lp.summarize([pair,other],['甲','乙'],True,None))

    def test_room_path_enemy_mismatch(self):
        a=branch()
        a['end']['room']=2
        self.assertFalse(rows(a,branch()))
        self.assertFalse(rows(dict(branch(),initial=[]),branch()))
        self.assertFalse(rows(dict(branch(),path=[]),branch()))

    def test_finish_is_not_hp_gain(self):
        a=branch()
        a.update(stop='combat_end')
        a['end'].update(kind=0,turn=0)
        schema=SimpleNamespace(enums={'decision_kind':['COMBAT_REWARD']})
        with patch.object(lp.steam_branches,'schema',return_value=schema):
            self.assertIn('当回合打赢',rows(a,branch())['依据'])
            a['end']['floor']=2
            self.assertFalse(rows(a,branch()))

    def test_report_carries_pair_and_escapes_labels(self):
        row=dict(visible={},options=[],top=0,kind='EVENT',explanation=[['依据','旧解释']])
        pair=dict(options=[dict(name='<甲>'),dict(name='乙')],rows=[['依据','新推演']])
        text=journal_view.teaching(row,dict(paired=pair))
        self.assertIn('新推演',text)
        self.assertIn('&lt;甲&gt;',text)
        self.assertNotIn('旧解释',text)

    def test_late_result_does_not_replace_new_packet(self):
        started,release=Event(),Event()
        class Advisor:
            planner=net=sender=None
            lock=Lock()
            stop=Event()
            def _recommend(self): pass
            def _lines(self,rec): raise AssertionError('stale render')
            def recommend(self,*args):
                self.rec=dict(seq=1,lines=['first'])
                self.last=dict(adv=dict(seq=1))
                return self.rec
        def evaluate(*args):
            started.set()
            release.wait(2)
            return dict(rows=[],options=[])
        estimate=SimpleNamespace(snapshot=lambda *_:{}, Mirror=lambda *_:SimpleNamespace(
            sync=lambda _:None,ep=SimpleNamespace(observation=lambda:None)))
        sh=SimpleNamespace(cfg={},seed_u64=1,rng_sets=[])
        live_explain.install(Advisor)
        obj=Advisor()
        with patch.dict(sys.modules,sts_bridge=SimpleNamespace(estimate=estimate)),patch.object(lp,'evaluate',evaluate):
            rec=obj.recommend(sh,{},'COMBAT_TURN',[(0,'x'),(1,'y')],None)
            self.assertTrue(started.wait(2))
            obj.last=dict(adv=dict(seq=2))
            release.set()
            obj._spire_future.result(timeout=3)
            self.assertNotIn('paired',rec)
            self.assertEqual({'adv':{'seq':2}},obj.last)
