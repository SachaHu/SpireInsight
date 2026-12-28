import unittest
from . import coach_methods, game_coach, steam_tools


class MethodTests(unittest.TestCase):
    def test_forced_followup_guard_requires_positive_alternatives(self):
        group=dict(steps=[['痛击',1]],playable_after_opening=['暴走','防御'])
        item=dict(name='compare_actions',result=dict(status='comparable',
                  trace=dict(a=[group],b=[dict(steps=[['暴走',1]])])))
        guard=coach_methods.conflicts_with_choices
        self.assertTrue(guard('前者剩5格挡；痛击先手只能接暴走，留0格挡。',[item]))
        self.assertFalse(guard('痛击先手并非只能接暴走。',[item]))
        self.assertFalse(guard('痛击先手模拟接了暴走。',[item]))
        self.assertFalse(guard('暴走后只能接打击。',[item]))
        group['playable_after_opening']=['暴走']
        self.assertFalse(guard('痛击先手只能接暴走。',[item]))

    def test_comparison_facts_require_matched_routes_and_check_direction(self):
        def group(steps):
            return [dict(route='已核对',complete=True,pairs=[1,2],steps=steps,
                         next_turn=dict(surviving_original_hp={'1':5}))]
        trace=dict(a=group([['打击',1],['痛击',2]]),b=group([['痛击',1],['打击',2]]))
        trace['b'][0]['next_turn']['surviving_original_hp']['1']=2
        public=dict(combat=dict(monsters=[dict(slot=2,intent='ATTACK_BUFF')]))
        metric=steam_tools._apportioned
        r=dict(status='comparable',horizon='next_turn',worlds_matched=2,
               a=dict(label='打击'),b=dict(label='痛击'),trace=trace,
               resources=dict(hp=metric([80,80],[80,80]),enemy_hp=metric([5,5],[2,2])))
        facts=lambda: coach_methods.comparison_facts(r,public)
        self.assertIn('先痛击让敌方总生命更低，平均少留3',facts()['敌方总生命'])
        self.assertIn('每对相同',facts()['我方生命'])
        self.assertIn('分配改变',facts()['对照边界'])
        trace['b'][0]['steps']=[['痛击',2],['打击',1]]
        self.assertNotIn('不支持必须',facts()['对照边界'])
        r['resources'].update(enemy_hp=metric([5,5],[5,5]),enemies_alive=metric([1,1],[1,1]))
        trace['b'][0]['next_turn']['surviving_original_hp']['1']=5
        self.assertIn('不支持必须',facts()['对照边界'])
        self.assertEqual(facts()['2号本回合攻击者']['B下回合'],'已退场')
        r['resources']['hp']=metric([79,80],[80,79])
        self.assertIn('逐对有差异',facts()['我方生命'])
        trace['b'][0]['steps'].append(['打击',1])
        self.assertIn('不同',facts()['显示牌名及出现次数'])
        trace['a'][0]['complete']=False
        self.assertFalse(facts())
        trace['a'][0]['complete']=True
        trace['a'][0]['pairs']=[1]
        self.assertFalse(facts())
        trace['a'][0]['pairs']=[1,2]
        r['horizon']='combat_exit_vs_next_turn'
        self.assertFalse(facts())

    def test_final_outcome_view_preserves_local_steps_and_explicit_detail(self):
        group=dict(route='打击打1号 → 防御。下回合存活敌人仅有2号30血',
                   steps=[['打击',1,2,0,77,{'1':6}],['防御',None,0,5,77,{'2':30}]])
        result=dict(trace=dict(a=[group],b=[group]))
        view=coach_methods.model_result(result,'为什么推荐？')['trace']['a'][0]
        self.assertNotIn('steps',view)
        self.assertEqual(view['末张牌打出后格挡'],5)
        self.assertIs(coach_methods.model_result(result,'逐步看能量'),result)
        self.assertIn('steps',group)
        group.pop('route')
        self.assertIs(coach_methods.model_result(result,'为什么推荐？'),result)

    def test_three_way_digest_requires_aligned_resources_and_shared_action(self):
        def path(card):
            steps = [[card,1,0,0]]
            if card!='暴走':
                steps.append(['暴走',1,0,0])
            return [dict(complete=True,steps=steps,pairs=[1,2],
                         next_turn={'block':0,'surviving_original_hp':{'2':30}})]
        def compare(card):
            resources={k:dict(equal=2,a=v,b=v) for k,v in
                       dict(hp=77,enemy_hp=30,potions=2,enemies_alive=1,gold=125,max_hp=80).items()}
            return dict(name='compare_actions',result=dict(status='comparable',worlds_matched=2,
                       horizon='next_turn',resources=resources,a=dict(action=30,label='暴走'),
                       b=dict(action={'痛击':23,'打击':9}[card],label=card),
                       trace=dict(a=path('暴走'),b=path(card))))
        tools = [compare('痛击'),compare('打击')]
        render = lambda: game_coach.evidence_text(tools)
        self.assertIn('三路都打了暴走',render())
        self.assertIn('2号 30 血',render())
        self.assertEqual(render().count('末次出牌'),3)
        r=tools[1]['result']
        r['resources']['potions']['equal']=1
        self.assertNotIn('三路',render())
        r['resources']['potions']['equal']=2
        end=r['trace']['b'][0]['next_turn']
        end['block']=5
        self.assertNotIn('三路',render())
        end['block']=0
        end['surviving_original_hp']={'1':30}
        self.assertNotIn('三路',render())
        end['surviving_original_hp']={'2':30}
        r['trace']['a'][0]['steps'][0][3]=5
        self.assertNotIn('三路',render())

    def test_skills_are_bound_to_capability(self):
        combat = dict(kind='COMBAT_TURN',combat={'turn':1})
        select = coach_methods.select
        self.assertEqual(select(combat,'如果有格挡',steam_tools.TOOLS),['comparison','sequence','block'])
        self.assertEqual(select(combat,'如果有格挡',[]),['limited'])
        self.assertEqual(select(dict(kind='campfire',can_compare=False),'牌组',steam_tools.TOOLS),
                         ['limited','campfire','deck'])
        self.assertNotIn('campfire',select(dict(kind='campfire',can_probe_hp=False),'升级',steam_tools.TOOLS))
        self.assertNotIn('secret',coach_methods.instructions(combat,'secret',steam_tools.TOOLS))

    def test_shared_sequence_and_cancelled_differences(self):
        trace = dict(a=[dict(complete=True,steps=[['暴走',1]])],
                     b=[dict(complete=True,steps=[['打击',1],['暴走',1]])],
                     shared_cards={'暴走':1})
        r = dict(status='comparable',a=dict(label='暴走'),b=dict(label='打击'),
                 worlds_matched=2,horizon='next_turn',trace=trace,
                 resources=dict(hp=dict(a=77,b=77,a_higher=1,b_higher=1)))
        def render():
            return game_coach.evidence(dict(name='compare_actions',result=r))
        self.assertIn('相互抵消',render())
        self.assertIn('都打了暴走',render())
        trace['b'][0]['complete']=False
        self.assertNotIn('模拟顺序',render())
        trace['b']*=2
        self.assertNotIn('都打了',render())
