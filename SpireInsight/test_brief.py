import unittest
from collections import Counter
from . import batch, brief, coach, deploy_study, power_check, timeline as t
from .capture import observation_digest


class Guide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace,cls.report=coach.load(batch.HERE)
        cls.guide=brief.compile_guide(cls.trace,cls.report)
        brief.enrich(cls.guide,cls.trace,cls.report)

    def test_coverage(self):
        counts=sum(self.guide['groups'].values(),Counter())
        self.assertEqual((counts['total'],counts['linked'],counts['single']),(1375,1295,80))
        self.assertEqual((counts['partial'],counts['unaligned']),(45,55))
        self.assertEqual(counts['deferred'],651)
        self.assertEqual(sum(bool(x.get('shop')) for x in self.guide['items']),27)
        self.assertEqual(self.guide['groups']['power']['total'],99)
        self.assertNotIn('power_check',brief.compile_guide(self.trace,self.report))
        self.assertEqual(len(self.guide['items'][156]['returns']),2)
        self.assertIn('喝药',self.guide['items'][156]['question'])

    def test_every_link(self):
        for x,n,r in zip(self.guide['items'],self.trace['nodes'],self.report['rows'],strict=True):
            self.assertEqual((x['index'],x['source']),(n['index'],n['observation']))
            e=r['experiment']
            if not e['pairs']:
                self.assertNotIn('b',x)
                continue
            for key in 'ab':
                self.assertEqual(x[key],r['description']['labels'][str(e[key])])
            self.assertNotEqual(x['a'],x['b'])
            self.assertTrue(x['question'].endswith(('？','。')))
            self.assertNotRegex(x['question'],'必胜|胜率|证明|一定|注定')
            if x['flip']:
                v=r['attribution']['tests'][x['flip']['test']]
                self.assertEqual((v['type'],v['comparison'],v['flipped']),('game_edit','same_actions',True))
                self.assertEqual(v['factor'],x['flip']['factor'])
            matched=[p for p in e['pairs'] if p['matched']]
            self.assertEqual(x['matched'],len(matched))
            if x['delta']:
                field=next(k for k,name in brief.FIELDS.items() if name==x['metric'])
                self.assertEqual(x['delta'],[p['a']['end'][field]-p['b']['end'][field] for p in matched])
            for seed,j in x['returns']:
                p=next(p for p in e['pairs'] if p['seed']==seed)
                self.assertEqual(p['b']['sequence'][j-1]['label'],p['a']['sequence'][0]['label'])
                self.assertEqual(p['b']['sequence'][j-2]['after']['kind'],n['kind'])

    def test_context_and_compatibility(self):
        guide=brief.compile_guide(self.trace,self.report)
        brief.enrich(guide,self.trace,dict(self.report,checksum='previous'))
        self.assertNotIn('power_check',guide)
        self.assertFalse(any('shop' in x or 'deep' in x for x in guide['items']))
        for item in guide['items']:
            if item['kind']=='card_choice':
                self.assertIn('药水提供临时选择',item['question'])
                self.assertNotIn('牌组已有',item['question'])
        self.assertIn('最多补 0',guide['items'][1229]['question'])
        self.assertEqual(guide['items'][193]['fire'][0],['升级无惧疼痛']*2)
        row=self.report['rows'][314]
        e=row['experiment']
        p=e['pairs'][0]
        partial=dict(p,a=dict(p['a'],won=False),b=dict(p['b'],won=None),matched=False)
        result=brief.summarize(self.trace['nodes'][314],dict(row,experiment=dict(e,pairs=[partial])))
        self.assertFalse(result['outcome'])
        self.assertIsNone(result['delta'])

    def replay(self,root,d):
        self.assertEqual(len({p['seed'] for p in d['pairs']}),len(d['pairs']))
        for p in d['pairs']:
            world=root.copy()
            world.determinize(int(p['seed']))
            self.assertEqual(observation_digest(world.observation()),observation_digest(root.observation()))
            for k in 'ab':
                ep=world.copy()
                branch=p[k]
                self.assertEqual(branch['actions'][0],d[k])
                for move in branch['actions']:
                    ep.step(move)
                if branch['stop']=='combat_end':
                    self.assertEqual(t._scalars(ep.observation(),t.RESOURCES),branch['end'])
                    self.assertFalse(t._scalars(ep.observation(),('turn',))['turn'])
                else:
                    self.assertEqual((ep.terminal,branch['terminal'],branch['won']),('VICTORY','VICTORY',True))

    def test_replay_selected_and_independent(self):
        indices=[]
        for i,a,b,diff in deploy_study.selected(self.report):
            d=self.guide['items'][i]['deep']['evidence']
            self.assertEqual((d['short'],d['a'],d['b'],len(d['pairs'])),(diff,a,b,8))
            self.replay(t.replay(i),d)
            indices.append(i)
        self.assertEqual(indices,[1098,1111,1145,1308])
        rows=self.guide['power_check']['evidence']['rows']
        self.assertEqual([d['seed'] for d in rows],list(power_check.SEEDS))
        for d in rows:
            ep=t.runtime()[0].episode(t.CONFIG,d['seed'])
            for move in d['prefix']:
                ep.step(move)
            if d.get('excluded'):
                self.assertTrue(ep.done or len(d['prefix'])==220)
                continue
            self.assertEqual(observation_digest(ep.observation()),d['observation'])
            self.replay(ep,d)
