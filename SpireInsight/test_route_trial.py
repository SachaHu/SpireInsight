import json
import unittest
from . import route_trial as trial


class RouteTrial(unittest.TestCase):
    def test_lesson_anchors(self):
        from .route_notes import attach
        note={'evidence':{}}
        attach(note,trial.t.timeline()['runtime'])
        groups=note['routes']
        for i,g in enumerate(groups):
            for row in g['rows']:
                self.assertEqual(row['same_node'],i<2)
                self.assertFalse(row['path_match'] or row['enemy_match'])
        second=groups[1]['rows'][1]
        self.assertEqual(second['health'],['56/75','68/75'])
        self.assertEqual(second['route_delta'],[-12,0,1])
        last=groups[-1]['rows'][-1]
        self.assertEqual(last['health'],['25/75','42/75'])
        self.assertEqual(last['route_delta'],[-17,2,2])

    def test_all_saved_actions_and_low_points(self):
        from . import route_risk
        data=route_risk.measure()
        self.assertEqual(data,json.loads(route_risk.RISK.read_bytes()))
        self.assertEqual([data[9][s][2] for s in ('elite','rest')],[11,32])

    def test_exclude_one_sided_death(self):
        from .route_notes import group
        p=next(iter(json.loads(trial.OUT.read_bytes())['pairs'].values()))
        p['rest'].update(end=None,stop='DEATH')
        row=group('test',[p],2,26,[208,207])['rows'][0]
        self.assertIsNone(row['route_delta'])
        self.assertEqual(row['stops'][1],'死亡')

    def test_worlds(self):
        data=json.loads(trial.OUT.read_bytes())
        root=trial.t.replay(314)
        root.set_hp(43)
        self.assertEqual(trial.observation_digest(root.observation()),data['spec']['source'])
        self.assertEqual(len(data['pairs']),6)
        for fire in (True,False):
            for seed in data['spec']['worlds']:
                p=data['pairs'][f'{fire}/{seed}']
                world=root.copy()
                if not fire:
                    world.remove_potion(1)
                world.determinize(int(seed))
                for key,move in [('elite',208),('rest',207)]:
                    r=p[key]
                    self.assertEqual(r['actions'][0],move)
                    ep=world.copy()
                    for action in r['actions']:
                        self.assertFalse(ep.step(action))
                    obs=ep.observation()
                    self.assertEqual(trial.t._kind(obs),'map')
                    for k,v in trial.t._scalars(obs,('act','floor','hp','gold')).items():
                        self.assertEqual(r['end'][k],v)
                a,b=p['elite'],p['rest']
                self.assertEqual(a['path'][-1],b['path'][-1])
                self.assertEqual(len(a['path'][-1]['node']),1)
                for k,v in trial.compare(a,b).items():
                    self.assertEqual(p[k],v)
                self.assertFalse(p['path_match'] or p['enemy_match'])
                for bad in [None,dict(b['end'],floor=25),dict(b['end'],kind='combat_turn')]:
                    self.assertIsNone(trial.compare(a,dict(b,end=bad))['route_delta'])
