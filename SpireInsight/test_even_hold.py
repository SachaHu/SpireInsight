"""Verify the persisted holdout and replay its two contrasting cases."""
import json
import unittest

from . import batch, even_hold


class EvenHoldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(even_hold.OUT.read_bytes())

    def test_all_predeclared_seeds_and_aligned_boundaries(self):
        self.assertEqual([row['seed'] for row in self.data['rows']], list(even_hold.SEEDS))
        self.assertEqual(self.data['scan_limit'], even_hold.SCAN_LIMIT)
        world_seeds = set()
        deltas = []
        for row in self.data['rows']:
            self.assertEqual(row['status'], 'selected')
            self.assertEqual(row['index'], len(row['prefix']))
            self.assertLess(row['index'], even_hold.SCAN_LIMIT)
            self.assertEqual(len(row['pairs']), 2)
            for pair in row['pairs']:
                self.assertNotIn(pair['seed'], world_seeds)
                world_seeds.add(pair['seed'])
                a, b = pair['a'], pair['b']
                self.assertEqual(a['short']['actions'][0], row['a'])
                self.assertEqual(b['short']['actions'][0], row['b'])
                self.assertEqual(a['short']['stop'], 'next_turn')
                self.assertEqual(b['short']['stop'], 'next_turn')
                self.assertEqual(even_hold.eligibility(a['fork'], b['fork']), 'selected')
                self.assertEqual(pair['comparison'], even_hold.comparison(a['long'], b['long']))
                self.assertEqual(pair['comparison']['status'], 'matched_combat_end')
                self.assertEqual(a['long']['end']['resources']['floor'], row['root']['resources']['floor'])
                self.assertEqual(b['long']['end']['resources']['floor'], row['root']['resources']['floor'])
                deltas.append(pair['comparison']['delta']['hp'])
        self.assertEqual(sorted(deltas), [-2, *([0] * 9), 3, 3])

    def test_engine_replays_neutral_and_direction_changing_cases(self):
        for seed in (8644, 8645):
            with self.subTest(seed=seed):
                recorded = next(row for row in self.data['rows'] if row['seed'] == seed)
                self.assertEqual(json.loads(batch.encode(even_hold.run(seed))), recorded)

    def test_runtime_mismatch_withholds_evidence(self):
        self.assertEqual(even_hold.summary(self.data['runtime'])['evidence'], self.data)
        self.assertEqual(even_hold.summary({'engine': 'other'})['evidence'], {})

    def test_terminal_outcomes_have_no_scalar_delta(self):
        for b in ('terminal', 'combat_end', 'step_limit', 'different_floor'):
            pair = even_hold.comparison({'stop': 'terminal'}, {'stop': b})
            self.assertEqual(pair, {'status': 'terminal_or_unmatched', 'stops': ['terminal', b]})


if __name__ == '__main__':
    unittest.main()
