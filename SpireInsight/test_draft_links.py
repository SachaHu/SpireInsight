import json
import unittest

from . import draft_links, draft_study


class DraftLinksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = json.loads(draft_study.OUTPUT.read_bytes())

    def test_matched_timing_counts_partition_the_saved_groups(self):
        for group, first_turn in (
            ('discovery', dict(higher=1, equal=2, lower=2)),
            ('holdout', dict(higher=4, equal=1, lower=3)),
        ):
            with self.subTest(group=group):
                summary = draft_links.timing_summary(self.study, group)
                existing = self.study['results'][group]
                stage = existing['stages'][2]
                self.assertEqual(summary['timing']['turn_one'], first_turn)
                for result in first_turn:
                    self.assertEqual(sum(c[result] for c in summary['timing'].values()), stage[result])
                self.assertEqual(summary['unmatched'] + stage['matched'], existing['pairs'])

    def test_lesson_links_timing_to_resources_and_keeps_causal_limits(self):
        note = dict(text='已有研究。', caution='三对终局不足以估计胜率。',
                    evidence=dict(three_combats=self.study))
        draft_links.add({'15': note})
        evidence = note['evidence']['draft_links']
        shockwave = evidence['shockwave']
        anger = evidence['anger']
        self.assertEqual(shockwave['gaps'], [0, -10, -11])
        self.assertEqual([play['turn'] for play in shockwave['plays']], [1])
        self.assertEqual(anger['gaps'], [11, 13, -14])
        self.assertEqual({play['turn'] for play in anger['plays']}, {1, 2, 3})
        self.assertIn('43 → 48、53 → 59', note['text'])
        self.assertIn('0 → 1、1 → 2', note['text'])
        self.assertIn('未计入时点比较', note['text'])
        self.assertIn('无法从出牌记录断言何时抽到', note['caution'])
