"""Integration checks for the shipped report and alternate legal action logs."""
import unittest
from . import coach, runbook, batch


class CoachTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace, cls.report = coach.load(batch.HERE)

    def test_coverage(self):
        r = self.report
        self.assertEqual(r['summary'], dict(steps=1375, experiments=1295, pairs=2590,
                                             tested=1295, tests=6340, changed=651))
        self.assertEqual(len(r['longer']['results']), 23)
        self.assertEqual(sum(len(item['pairs']) for item in r['longer']['results']), 69)
        for node, row in zip(self.trace['nodes'], r['rows'], strict=True):
            self.assertEqual(len(row['experiment']['pairs']), 2 if node['branchable'] else 0)
            self.assertEqual(bool(row['attribution']['tests']), node['branchable'])
            self.assertEqual(row['description']['evidence']['action']['id'], node['chosen'])
            self.assertEqual(len(coach.lesson(row)), 6)

    def test_comparable_enemies(self):
        rows = self.report['rows']
        self.assertIn('敌方总生命 -3', rows[4]['comparison'])
        for i in (427, 495):
            self.assertNotIn('敌方总生命', rows[i]['comparison'])

    def test_refuse_changed_data_or_version(self):
        with self.assertRaises(ValueError):
            coach.validate(self.report, dict(self.trace, seed=43))
        with self.assertRaises(ValueError):
            coach.validate(dict(self.report, summary={}), self.trace)
        stale = {k:v for k,v in self.report.items() if k != 'checksum'}
        stale['signatures'] = {}
        stale['checksum'] = batch.digest(batch.encode(stale))
        with self.assertRaises(ValueError):
            coach.validate(stale, self.trace)

    def test_no_free_form_or_missing_evidence(self):
        row = self.report['rows'][4]
        order = [item['id'] for item in coach.lesson(row)]
        for output in (order[:-1], ['step-5/context']+order[1:], order[::-1], '99%'):
            with self.assertRaises(ValueError):
                coach.lesson(row, lambda _: output)
        order[0],order[1] = order[1],order[0]
        self.assertEqual(coach.lesson(row, lambda _: order)[0]['text'], row['description']['reason'])

    def test_offline_death_and_disagreement(self):
        actions = [207,209,207,207,0,0,0,0,0]
        trace = runbook.reconstruct(42, actions)
        self.assertFalse(trace['win'])
        self.assertEqual(trace['actor'], 'supplied_actions')
        self.assertTrue(any(n['preference_disagreement'] for n in trace['nodes']))
        for invalid in (actions[:-1], actions+[0], [True], [-1], []):
            with self.assertRaises(ValueError):
                runbook.reconstruct(42, invalid)
