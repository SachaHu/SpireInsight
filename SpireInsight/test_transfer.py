import json
import unittest
from . import transfer as tr, timeline as t, coach
from .capture import observation_digest


class TransferTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data=json.loads(tr.OUT.read_bytes())
        cls.rows=cls.data['rows']

    def test_every_point_and_label(self):
        scans=[s for row in self.rows.values() for s in [row['base']]+[v['scan'] for v in row['variants']]]
        scans.extend(r[k]['scan'] for r in self.data['holdout'] for k in ('route','reward') if r[k])
        self.assertEqual(sum(len(x['points']) for x in scans),1502)
        for scan in scans:
            expanded=[(hp,r['action']) for r in scan['ranges'] for hp in range(r['low'],r['high']+1)]
            self.assertEqual(expanded,[(p['hp'],p['preferred']) for p in scan['points']])
            self.assertEqual([hp for hp,_ in expanded],list(range(1,scan['state']['max_hp']+1)))
            for p in scan['points']:
                self.assertAlmostEqual(sum(p['p']),1,places=6)
                self.assertEqual(scan['order'][p['p'].index(max(p['p']))],p['preferred'])

    def test_independent_prefixes_and_transitions(self):
        self.assertEqual([r['seed'] for r in self.data['holdout']],list(tr.HOLDOUT))
        for r in self.data['holdout']:
            ep=t.runtime()[0].episode(t.CONFIG,r['seed'])
            for i,move in enumerate(r['prefix']+[None]):
                for node in (r['route'],r['reward']):
                    if not node or node['index']!=i:
                        continue
                    self.assertEqual(observation_digest(ep.observation()),node['observation'])
                    self.check_boundaries(ep,node['scan'],node['kind'])
                if move is not None:
                    ep.step(move)
        self.assertEqual([r['route']['scan']['ranges'] for r in self.data['holdout'] if r['route']],
            [[dict(low=1,high=87,action=208)],[dict(low=1,high=43,action=208),dict(low=44,high=75,action=207)]])

    def check_boundaries(self,ep,scan,kind):
        for r in scan['ranges']:
            for hp in {r['low'],r['high']}:
                copy=ep.copy()
                copy.set_hp(hp)
                win,options=t._policy(copy,copy.observation(),kind)
                self.assertEqual(win,r['action'])
                self.assertEqual([o['probability'] for o in options],scan['points'][hp-1]['p'])

    def test_live_boundaries_and_interventions(self):
        trace,report=coach.load(tr.batch.HERE)
        expected={'71':[[1],[1]],'314':[[1,38],[1,42],[1,46],[1,49]],
                  '593':[[1,84],[1],[1,68]],'887':[[1]],'940':[[1,15,28],[1]]}
        self.assertEqual(report['rows'][887]['description']['evidence']['before']['emerald_key'],0)
        for k,row in self.rows.items():
            i=int(k)
            root=t.replay(i,trace)
            self.assertEqual(row['deck'],root.deck())
            variants=[(root,row['base'])]
            for item in row['variants']:
                self.assertTrue(item['same'])
                ep=root.copy()
                if item['mode']=='clear':
                    ep.clear_potions()
                elif item['mode']=='remove':
                    self.assertEqual(ep.remove_potion(item['slot']),item['item'])
                else:
                    ep.upgrade_card(item['slot'])
                variants.append((ep,item['scan']))
            self.assertEqual([[x['low'] for x in scan['ranges']] for _,scan in variants],expected[k])
            for ep,scan in variants:
                self.check_boundaries(ep,scan,trace['nodes'][i]['kind'])
            self.assertEqual(observation_digest(root.observation()),row['observation'])
        self.assertEqual([r['action'] for r in self.rows['940']['base']['ranges']],[240,122,240])
        self.assertEqual([r['action'] for r in self.rows['593']['variants'][0]['scan']['ranges']],[122])
