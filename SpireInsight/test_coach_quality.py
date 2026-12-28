import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from . import coach_api, coach_eval, coach_methods, coach_quality, coach_tools, game_coach


class EvaluationTests(unittest.TestCase):
    def test_fixed_split_and_review_fields(self):
        dev,hold = coach_eval.DEVELOPMENT,coach_eval.HOLDOUT
        self.assertEqual((len(dev),len(hold)),(18,8))
        self.assertEqual({c.group for c in hold.values()},
                         {f'seed-{i}' for i in (8640,8642,8644,8645,7251,7253,43,7249)})
        self.assertFalse({c.group for c in dev.values()} & {c.group for c in hold.values()})
        for key,c in {**dev,**hold}.items():
            self.assertEqual(len(set(c.candidates)),2,key)
            self.assertTrue(c.review and c.evidence and all(x.strip() for x in
                (*c.candidates,*c.evidence,*c.review,c.alternative,c.boundary,c.source,c.group,c.kind)),key)
        with TemporaryDirectory() as folder:
            report='\n'.join(coach_quality.report(Path(folder)))
            self.assertIn('0 / 5',report)
            for c in hold.values():
                self.assertNotIn(c.question,report)

    def test_do_not_grade_truncated_text_or_fallback(self):
        with TemporaryDirectory() as folder:
            p=Path(folder)/'reply.json'
            for record in (dict(actual='没问题',calls=[dict(finish='length')]),
                           dict(out=dict(answer='本机证据',invalid=True))):
                p.write_text(json.dumps(record),encoding='utf8')
                text,flags=coach_eval.read_record(p)
                self.assertTrue(text and flags)
            for value in ['片段</｜DSML｜calls>', '答复\n```json\n{"role":"assistant","tool_calls":[]}\n```']:
                self.assertTrue(coach_eval.reply_issues(value))
            (p.parent/'tie77_usage.json').write_text('{}',encoding='utf8')
            self.assertIn('已变化',coach_quality.baseline(p.parent,'tie77_usage'))

    def test_failure_cases_require_semantic_review(self):
        # These intentionally wrong answers are simulated, never actual API data.
        for case,answer in [('slime-block','格挡到1就能无伤，模型肯定为了保血。'),
                            ('camp-92','两组推演说明测了两个血量。'),
                            ('steam-counter','面板首选必然打掉更多血。')]:
            self.assertIn(case,coach_eval.DEVELOPMENT)
            self.assertFalse(coach_eval.reply_issues(answer))

    def test_replay_node_capabilities_gate_actual_tools(self):
        node=dict(kind='combat_turn',can_compare=True,can_probe_hp=False)
        def names():
            return [t['function']['name'] for t in coach_methods.available_tools(node,coach_tools.TOOLS)]
        self.assertEqual(names(),['compare_actions'])
        node.update(can_compare=False)
        self.assertEqual(names(),[])
        node.update(kind='campfire',can_probe_hp=True,upgradeable_cards=[])
        self.assertEqual(names(),['probe_hp','scan_hp'])

    def test_history_sample_units_and_opposite_directions(self):
        def tool(name,**r):
            return dict(name=name,result=dict(status='comparable',**r))
        tip=coach_methods.conclusion([tool('probe_upgrade',hp=73),
            tool('compare_actions',hp_direction_counts=dict(a_higher=1,b_higher=1))])
        self.assertIn('生命相同',tip)
        self.assertIn('方向相反',tip)
        self.assertIn('战后和下回合',coach_methods.conclusion([tool('compare_actions',same_turn_winner='b')]))

    def test_terminal_and_resource_tradeoff(self):
        def render(**fields):
            return game_coach.evidence(dict(name='compare_actions',result=dict(
                a=dict(label='打击'),b=dict(label='防御'),status='comparable',worlds_matched=2,**fields)))
        text=render(same_turn_winner='a',worlds_with_same_turn_win=2)
        self.assertIn('防御进入下回合',text)
        self.assertNotIn('平均生命',text)
        text=render(horizon='next_turn',resources=dict(hp=dict(a=78,b=80),
                    enemies_alive=dict(a=1,b=2),potions=dict(a=1,b=0)))
        self.assertIn('更多敌人',text)
        self.assertIn('药水 1 / 0',text)
        text=render(horizon='next_turn',resources=dict(hp=dict(a=80,b=80),enemy_hp=dict(a=2,b=5)))
        self.assertIn('打击让敌人平均少 3 血',text)


class ArchivedAnswers(unittest.TestCase):
    folder=Path(__file__).resolve().parents[1]/'private'

    def test_flash_trade_does_not_reverse_enemy_hp(self):
        path=self.folder/'facts-steam-trade-a.json'
        if not path.exists():
            self.skipTest('local trade archive unavailable')
        data=json.loads(path.read_bytes())
        results=[tool['result'] for tool in data['out']['tools']]
        trade, same_foes = [coach_methods.comparison_facts(r,data['context']) for r in results]
        self.assertIn('先防御让我方生命更高，平均多留2',trade['我方生命'])
        self.assertIn('先打击→2号让存活敌人数更低',trade['存活敌人数'])
        self.assertNotIn('敌方总生命',trade)
        self.assertIn('先防御让我方生命更高，平均多留4',same_foes['我方生命'])
        self.assertIn('先打击→1号让敌方总生命更低，平均少留4',same_foes['敌方总生命'])

    def test_flash_first_replay_checks_choice_not_necessity(self):
        path=self.folder/'m4-slime-flash-first.json'
        fixture=self.folder/'m4-slime-offline.json'
        if not path.exists() or not fixture.exists():
            self.skipTest('local Flash comparison unavailable')
        actual=json.loads(path.read_bytes())
        data=json.loads(fixture.read_bytes())
        self.assertEqual(actual['question'],data['question'])
        self.assertEqual([row['finish'] for row in actual['calls']],['tool_calls','stop'])
        tools=[]
        for old in actual['out']['tools']:
            pair=old['result']
            new=data['results'][f"{pair['a']['action']}/{pair['b']['action']}"]
            self.assertEqual(pair['resources'],new['resources'])
            for side in ('a','b'):
                group,=new['trace'][side]
                self.assertEqual(group['steps'],pair['trace'][side][0]['steps'])
                self.assertEqual(group['pairs'],[1,2])
                self.assertGreater(len(group['playable_after_opening']),1)
                if pair[side]['action']==23:
                    self.assertEqual(set(group['playable_after_opening']),{'打击','暴走','防御'})
            tools.append(dict(name='compare_actions',result=new))
        self.assertIn('多种牌可选',game_coach.evidence_text(tools))
        self.assertIn('勿断言唯一',coach_methods.conclusion(tools))

    def test_archived_slime_missing_process_and_length(self):
        if not all((self.folder/(k+'.json')).exists() for k in coach_quality.BASELINES):
            self.skipTest('local research archives unavailable')
        for name in coach_quality.BASELINES:
            self.assertNotIn('文件已变化',coach_quality.baseline(self.folder,name))
        original=json.loads((self.folder/'tie77_usage.json').read_bytes())
        self.assertTrue(all('trace' not in t['result'] for t in original['out']['tools']))
        self.assertIn('截断',coach_quality.baseline(self.folder,'tie77_plus'))
        self.assertIn('预升级前后生命相同',coach_quality.baseline(self.folder,'coachauto2_usage'))

    def test_local_replay_payloads(self):
        if not all((self.folder/k).exists() for k in ('quality-pairs.json','m4-slime-offline.json')):
            self.skipTest('local replay artifacts unavailable')
        rows=dict(coach_quality.local_checks(self.folder))
        self.assertEqual(len(rows),5)
        self.assertIn('更多敌人',rows['steam-trade'])
        self.assertIn('痛击→1号让敌人平均少 3 血',rows['steam-counter'])
        self.assertIn('终点不同',rows['steam-exit'])

    def test_archived_campfire_calls_replayed_through_local_transport(self):
        path=self.folder/'coachauto2_usage.json'
        if not path.exists():
            self.skipTest('local archive unavailable')
        data=json.loads(path.read_bytes())
        args=[dict(a=208,b=207),dict(card_index=10,hp=73)]
        function_calls=[dict(id=str(i),type='function',
                             function=dict(name=t['name'],arguments=json.dumps(args[i])))
                        for i,t in enumerate(data['tools'])]
        settings=(urlsplit('https://api.deepseek.com'),'mock','deepseek-flash')
        with patch.object(coach_api,'config',return_value=settings), \
             patch.object(coach_api,'_request',side_effect=[dict(tool_calls=function_calls),dict(truncated=True)]) as request:
            out=coach_api.ask(92,'在两个不同血量测试过吗？',[])
        self.assertTrue(out['invalid'])
        for new,old in zip(out['tools'],data['tools'],strict=True):
            self.assertEqual(new['name'],old['name'])
            for key in ('status','hp','preferred_before','preferred_after','hp_direction_counts','card'):
                self.assertEqual(new['result'].get(key),old['result'].get(key))
        self.assertEqual(request.call_count,2)
        payload=request.call_args.args[1]
        self.assertNotIn('tools',payload)
        self.assertEqual(payload['messages'][-1]['role'],'tool')
        self.assertIn('预升级前后生命相同',payload['messages'][0]['content'])
