import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from . import steam_tools


def _finish(hp=50, enemy=12, foes=((1,0),)):
    return dict(end=dict(hp=hp, enemy=enemy, foes=foes, max_hp=80, gold=99, potions=1),
                stop="next_turn", path=["secret route"], initial="secret enemy", actions=[7,8])


class EvidenceTests(unittest.TestCase):
    def test_route_keeps_second_target_and_requires_verified_survivors(self):
        end = _finish(enemy=2)['end']
        trace = dict(steps=[['痛击',1,1,0,80,{'1':2,'2':2}],
                            ['打击',2,None,None,None,None]], complete=True,
                     next_turn=dict(surviving_original_hp={'1':2}))
        route = steam_tools._route_text
        self.assertEqual(route(trace,end), '痛击打1号 → 打击打2号。下回合存活敌人仅有1号2血')
        self.assertIsNone(route(dict(trace,complete=False),end))
        self.assertIsNone(route(trace,dict(end,enemy=5)))
        self.assertIsNone(route(trace,dict(end,foes=[(1,0),(2,0)])))

    def test_trace_groups_and_shared_cards(self):
        a, b = _finish(), _finish()
        a['trace'] = dict(steps=[['暴走', 1, 2, 0, 77, {'1': 6, '2': 30}]], complete=True)
        b['trace'] = dict(steps=[['打击', 1, 2, 0, 77, {'1': 8, '2': 30}],
                                 ['暴走', 1, 1, 0, 77, {'2': 30}]], complete=True)
        full = dict(a=a, b=b, reason=None)
        result = steam_tools._summary([full, full], 1, 2)['trace']
        self.assertEqual(result['a'][0]['samples'], 2)
        self.assertEqual(result['a'][0]['pairs'], [1,2])
        self.assertEqual(result['b'][0]['steps'][1][:3], ['暴走', 1, 1])
        self.assertEqual(result['shared_cards'], {'暴走': 1})
        x = dict(a=dict(a,trace=dict(a['trace'],playable_after_opening=['打击','防御'])), b=b,reason=None)
        y = dict(a=dict(a,trace=dict(a['trace'],playable_after_opening=['打击'])), b=b,reason=None)
        self.assertEqual(len(steam_tools._summary([x,y],1,2)['trace']['a']),2)
        partial = dict(full, b=dict(b, trace=dict(b['trace'], complete=False)))
        result = steam_tools._summary([full, partial], 1, 2)['trace']
        self.assertEqual([g['samples'] for g in result['b']], [1, 1])
        self.assertNotIn('shared_cards', result)

    def test_trace_stops_at_simulated_draw_without_stopping_simulation(self):
        from time import perf_counter
        import numpy as np

        class Episode:
            def __init__(self):
                self.step_index = 0

            def observation(self):
                index = self.step_index
                return dict(mask=np.ones((1, 3), dtype=bool), index=index,
                            map=[[]], monsters=[[(1, 0, 0, 10)]])

            def engine_actions(self):
                return [(self.step_index, ('play 0 t0', 'play 0 t0', 'end')[self.step_index])]

            def step(self, action):
                self.step_index += 1
                return False

        ep = Episode()
        branches = steam_tools.live_pairs
        with (patch.object(branches, '_trace_hand', side_effect=lambda obs: [(obs['index'], 0)]),
              patch.object(branches, '_frame', side_effect=lambda obs: dict(
                  floor=1, act=1, turn=1 if obs['index'] < 3 else 2, hp=77)),
              patch.object(branches, '_value', return_value=2),
              patch.object(branches.capture, 'observation_digest', side_effect=lambda obs: obs['index'])):
            net = SimpleNamespace(greedy=lambda obs, mask: obs['index'])
            result = branches._branch(ep, 0, net, {}, perf_counter() + 1, {}, lambda: False,
                                      trace_names=['原手牌'])
        self.assertEqual(result['actions'], [0, 1, 2])
        self.assertEqual(result['stop'], 'next_turn')
        self.assertEqual(result['trace'], dict(steps=[['原手牌', 1, 2, 2, 77, {'1': 10}]],
                        complete=False,next_turn=dict(block=2,surviving_original_hp={'1':10})))

    def test_summary_matches_and_omits_hidden_data(self):
        pairs = [
            dict(a=_finish(47,11), b=_finish(50,14), reason=None,world="hidden seed"),
            dict(a=_finish(50,13), b=_finish(50,14), reason=None,world="hidden seed"),
        ]
        summary = steam_tools._summary(pairs,{"action":1},{"action":2})
        self.assertEqual(summary["status"],"comparable")
        self.assertEqual(summary["resources"]["hp"]["a_minus_b"],-1.5)
        self.assertEqual(summary["resources"]["enemy_hp"]["b_higher"],2)
        for field in ("secret","seed","path","initial","actions","world\x22"):
            self.assertNotIn(field, json.dumps(summary))
        pairs[0]["b"]["end"]["foes"] = ((2,0),)
        self.assertNotIn("enemy_hp",steam_tools._summary(pairs,1,2)["resources"])

    def test_short_or_incompatible_results_have_no_averages(self):
        pair = dict(a=_finish(), b=_finish(), reason=None)
        self.assertEqual(steam_tools._summary([pair],1,2)["status"],"insufficient")
        other = dict(pair,reason="不同")
        result = steam_tools._summary([pair,other],1,2)
        self.assertEqual((result["status"],result["worlds_matched"]),("insufficient",1))
        self.assertNotIn("resources",result)

    def test_win_asymmetric_no_health_comparison(self):
        path = [(1,2,3)]
        a = dict(stop="combat_end",path=path,initial=[(1,2)],
                 end=dict(kind=0,act=1,floor=2))
        b = dict(stop="next_turn",path=path,initial=[(1,2)],
                 end=dict(kind=1,act=1,floor=2))
        pair = dict(a=a,b=b,reason="不同")
        schema = SimpleNamespace(enums={"decision_kind":["COMBAT_REWARD"]})
        with patch.object(steam_tools.steam_branches,"schema",return_value=schema):
            result=steam_tools._summary([pair,pair],1,2)
        self.assertEqual(result["same_turn_winner"],"a")
        self.assertNotIn("resources",result)


class ResearchTests(unittest.TestCase):
    def setUp(self):
        # Do not load BLAS during discovery before capture.Runtime fixes its thread count.
        import numpy as np
        def move(adjusted):
            return np.array([0.8,0.2]) if adjusted["scalars"][0,6] < 4 else np.array([0.2,0.8])
        self.gs = {
            "class":"IRONCLAD","selfsts":{"language":"ZHS","seed":"PRIVATE"},
            "act":1,"floor":3,"current_hp":62,"max_hp":80,"gold":99,
            "deck":[dict(id="Strike_R",name="打击",upgrades=0,uuid="PRIVATE")],
            "potions":[],"relics":[],
            "combat_state":{"turn":1,"player":{"energy":3,"block":0},
                            "draw_pile":["PRIVATE"],
                            "monsters":[dict(name="蜥蜴",current_hp=10,block=0,intent="ATTACK",
                                            move_adjusted_damage=8,move_hits=1,secret="PRIVATE")],
                            "hand":[dict(name="防御",id="Defend_R",upgrades=0,cost=1,uuid="PRIVATE")]},
        }
        self.obs = {"scalars":np.array([[0,0,1,3,62,80,0]])}
        mask=np.array([True,True])
        self.cands = [(0,"play 0 tn"),(1,"end")]
        self.sh = SimpleNamespace(env=SimpleNamespace(engine_actions=lambda:self.cands),
                                  observation=lambda:self.obs,mask=lambda:mask)
        self.net = SimpleNamespace(logits=lambda obs,_:move(obs))
        self.rec = {"kind":"COMBAT_TURN","decision":15,"top":0,"free_kill":False}
        advisor = SimpleNamespace(probabilities=lambda p,_:p)
        net = SimpleNamespace(greedy_action=np.argmax)
        self.enterContext(patch.dict(sys.modules,{
            "sts_env":SimpleNamespace(_native=None),"sts_bridge.advisor":advisor,"sts_bridge.net":net,
        }))
        self.enterContext(patch.object(steam_tools.steam_branches,"compare_wire"))
        self.enterContext(patch.object(steam_tools.steam_branches,"schema",
                                     return_value=SimpleNamespace(col=lambda *_:6)))
        self.enterContext(patch.object(steam_tools.live_pairs,"_label",side_effect=lambda move,*_:
                                     "防御" if move.startswith("play") else "结束回合"))

    def build(self):
        return steam_tools.Research(self.sh,self.net,self.gs,self.rec,self.cands,None)

    def test_visible_snapshot_and_deck(self):
        instance=self.build()
        public=instance.context(15)
        self.assertEqual(public["combat"]["monsters"][0]["move_adjusted_damage"],8)
        deck=instance.call(15,"inspect_deck",{})
        self.assertEqual(deck["cards"][0]["name"],"打击")
        joined=json.dumps([public,deck])
        for field in ("PRIVATE","draw_pile","seed","uuid","move\x22"):
            self.assertNotIn(field,joined)

    def test_dome_hides_intent_and_forbids_intervention(self):
        self.gs["relics"]=[{"id":"Runic Dome"}]
        instance=self.build()
        public=instance.context(15)
        self.assertNotIn("intent",public["combat"]["monsters"][0])
        self.assertEqual(public["available_tools"],["inspect_deck"])
        self.assertEqual([tool["function"]["name"] for tool in instance.TOOLS],["inspect_deck"])
        for tool, args in (("probe_block",{"block":8}),("compare_actions",{"a":0,"b":1})):
            with self.assertRaises(ValueError):
                instance.call(15,tool,args)

    def test_probe_single_input_and_validates(self):
        instance=self.build()
        result=instance.call(15,"probe_block",{"block":8})
        self.assertEqual(result["choice_after"]["action"],1)
        self.assertEqual(result["choice_before"]["action"],0)
        self.assertEqual(self.obs["scalars"][0,6],0)
        for index,name,args in ((14,"inspect_deck",{}),(15,"probe_block",{"block":True}),
                                (15,"probe_block",{"block":1000}),(15,"probe_hp",{"hp":60})):
            with self.assertRaises(ValueError):
                instance.call(index,name,args)

    def test_block_scan_uses_current_threat_and_restores_state(self):
        instance=self.build()
        before=instance.obs['scalars'].copy()
        scan=instance.call(15,'scan_block',{})
        self.assertEqual(scan['changed_at'],[4,7,8,9])
        self.assertEqual(scan['baseline']['action'],0)
        self.assertEqual([p['block'] for p in scan['points']],[0,1,4,7,8,9])
        self.assertEqual(scan['points'][2]['choice']['action'],1)
        self.assertTrue((before==instance.obs['scalars']).all())
        with self.assertRaises(ValueError):
            instance.call(15,'scan_block',{'block':3})
        self.gs['relics']=[{'id':'Runic Dome'}]
        with self.assertRaises(ValueError):
            self.build().call(15,'scan_block',{})
