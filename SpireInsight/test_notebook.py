"""Reproduce the archived counterexamples using real engine actions."""
import json
import gzip
import unittest
from . import notebook as n, draft_study, opening, timeline as t, coach, server, batch
from .capture import observation_digest


class NotebookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace,cls.report=coach.load(batch.HERE)
        cls.notes=n.lessons(cls.trace,cls.report)
        cls.long=n.read(n.OUT)
        cls.draft=n.read(draft_study.OUTPUT)

    def test_payload_and_scope(self):
        self.assertEqual(len(self.notes),28)
        self.assertEqual(n.lessons({},dict(trace_sha256='unrelated')),{})
        identity,raw=server.review_payload(batch.HERE)
        data=json.loads(gzip.decompress(raw))
        self.assertNotEqual(identity,self.report['checksum'])
        self.assertEqual(data['notes'],self.notes)
        for r in data['report']['longer']['results']:
            audit=data['guide']['extended'][str(r['index'])]
            self.assertTrue(audit['strict'])
            self.assertEqual(r['summary']['endpoint_hp'],audit['hp'])
            if r['index'] in (208,249,314,598):
                self.assertIsNone(audit['hp']['mean_difference'])
        self.assertIn('2/3 次击心胜利',self.notes['15']['text'])
        self.assertIn('第 31 层',self.notes['303']['text'])
        self.assertIn('四张共 36',self.notes['363']['text'])
        self.assertNotIn('<script',n.standalone(self.notes))

    def test_opening_including_failure(self):
        rows=n.read(opening.OUT)
        self.assertEqual(rows['groups']['discovery']['lower'],4)
        self.assertEqual(rows['groups']['holdout']['higher'],11)
        self.assertEqual(rows['groups']['holdout']['equal'],37)
        for case in rows['cases']:
            if case.get('excluded'):
                continue
            self.assertEqual(len(case['pairs']),8)
            self.assertEqual(len(set(p['world'] for p in case['pairs'])),8)
            for p in case['pairs']:
                self.assertEqual([p['a']['path'][i]['label'] for i in (0,1)],
                                 [p['b']['path'][i]['label'] for i in (1,0)])
        self.assertEqual(opening.measure(3207),next(x for x in rows['cases'] if x['seed']==3207))

    def test_path_mismatch_rejected(self):
        import copy
        pair=copy.deepcopy(self.draft['cases'][0]['pairs'][0])
        self.assertEqual(draft_study.differences(pair),[-7,-7,-25])
        pair['a']['route'][0]['node']=[999]
        self.assertEqual(draft_study.differences(pair),[])
        self.assertEqual(self.draft['results']['discovery']['deaths'],dict(a=0,b=1))
        self.assertEqual(self.draft['results']['holdout']['reversal'],4)

    def test_draft_all_arms_replay(self):
        for case in self.draft['cases']:
            if case.get('excluded'):
                continue
            ep=t.runtime()[0].episode(t.CONFIG,case['seed'])
            for action in case['prefix']:
                ep.step(action)
            self.assertEqual(observation_digest(ep.observation()),case['observation'])
            draft_study.route_check(case,ep)

    def test_actual_terminal_actions(self):
        roots={i:t.replay(i,self.trace) for i in (15,303)}
        case=self.draft['cases'][0]
        data=n.read(n.TERMINAL)['pairs']
        for idx,pairs in [(15,data),(303,self.long['rows']['303']['pairs'])]:
            for j,pair in enumerate(pairs):
                world=roots[idx].copy()
                world.determinize(int(pair['world' if idx==15 else 'seed']))
                for k in 'ab':
                    ep=world.copy()
                    prefix=case['pairs'][j][k]['actions'] if idx==15 else []
                    steps=prefix+pair[k]['actions']
                    for move in steps:
                        ep.step(move)
                    self.assertTrue(ep.done)
                    self.assertEqual(ep.terminal,pair[k]['stop' if idx==15 else 'terminal'])
                    self.assertEqual(ep.terminal=='VICTORY',pair[k]['won'])

    def test_combo_spans_are_reproducible(self):
        for idx in (347,356,363):
            row=self.long['rows'][str(idx)]
            self.assertEqual(len(set(row['worlds'])),8)
            root=t.replay(idx,self.trace)
            for pair in row['pairs']:
                world=root.copy()
                world.determinize(int(pair['seed']))
                for k in 'ab':
                    ep=world.copy()
                    for move,snap in zip(pair[k]['actions'],pair[k]['evidence'],strict=True):
                        obs=ep.observation()
                        self.assertEqual(t._scalars(obs,('turn','hp','energy','block')),
                                         {key:snap[key] for key in ('turn','hp','energy','block')})
                        ep.step(move)
                    self.assertEqual(t._scalars(ep.observation(),t.RESOURCES),pair[k]['end'])
