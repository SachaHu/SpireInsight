import json
import unittest
from collections import Counter
from . import batch, coach, even, even_long


class EvenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace,cls.report=coach.load(batch.HERE)
        cls.data=json.loads(even.OUT.read_bytes())
        cls.long=json.loads(even_long.OUT.read_bytes())

    def test_all_original_worlds_replay(self):
        self.assertEqual(even.generate(self.trace,self.report),self.data)
        self.assertEqual(len(self.data['rows']),630)
        pairs=[p for v in self.data['rows'].values() for p in v]
        self.assertEqual(Counter(p['status'] for p in pairs),
                         dict(changed=439,identical=646,other=150,mismatch=25))
        self.assertEqual(Counter(p['action']['status'] for p in pairs),
                         dict(later=837,other_target=69,replaced=58,absent=296))
        for p in pairs:
            if p['status']=='identical':
                self.assertEqual(*p['digests'])
            if p['status']=='mismatch':
                self.assertNotEqual(*p['keys'])
                self.assertFalse(p['changes'])
            if p['changes']:
                self.assertEqual(*p['keys'])
                self.assertNotEqual(*p['digests'])

    def test_extensions_keep_short_prefix_and_world(self):
        self.assertEqual(even_long.select(self.data['rows']),self.long['picks'])
        self.assertEqual(self.long['checksum'],self.report['checksum'])
        for i,saved in self.long['rows'].items():
            pairs=self.report['rows'][int(i)]['experiment']['pairs']
            _,actual=even_long.study((i,pairs,self.data['rows'][i],saved))
            self.assertEqual(actual,saved)
        end=self.long['rows']
        self.assertEqual([p['second'] for p in end['550']],[None,None])
        self.assertEqual([p['end'] for p in end['550']],[-1,-3])
        self.assertEqual([p['second'] for p in end['1291']],[0,25])
        for p in end['1291']:
            self.assertIsNone(p['end'])
            for side in 'ab':
                self.assertEqual((p[side]['terminal'],p[side]['won']),('VICTORY',True))
        for i in ('951','952','970','1203'):
            self.assertEqual([p['end'] for p in end[i]],[0,0])
        self.assertEqual(end['970'][1]['second'],-4)
        self.assertIsNone(end['970'][1]['b']['first_seen'])
        self.assertEqual(end['1203'][1]['second'],-6)

    def test_teaching_numbers_and_action_scope(self):
        d=self.data['rows']
        self.assertEqual([p['options'] for p in d['550']],[[11,15],[13,15]])
        self.assertEqual(d['1203'][1]['changes']['格挡'],[28,86])
        self.assertEqual(d['1203'][1]['changes']['能力与状态'],[['玩家 力量 ×22'],['玩家 力量 ×19']])
        self.assertEqual(d['1291'][1]['changes']['能量'],[3,2])
        self.assertEqual(d['1291'][0]['status'],'identical')
        self.assertEqual(d['970'][1]['action']['status'],'absent')
        self.assertEqual(d['970'][1]['changes']['手牌与费用'][0].count('晕眩 · 特殊费用'),2)
        self.assertEqual(d['502'][0]['action']['status'],'other_target')
        self.assertEqual(d['15'][0]['action']['status'],'replaced')
        self.assertEqual(d['952'][0]['action'],dict(status='later',step=2))
        self.assertEqual(even.contrast({'牌':['甲','乙']},{'牌':['乙','甲']}),{})
