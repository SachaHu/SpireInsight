import unittest
from .lab import HERE, read
from . import study
from .teach import recheck


class FactorTests(unittest.TestCase):
    def test_belt_and_independent_seeds(self):
        study_data = read(HERE/'study.json')
        original = {c['seed']:c for g in study_data['cohorts'].values() for c in g['cases']}
        data = read(HERE/'factor.json')
        self.assertEqual(data['belt'], ['PowerPotion', 'FairyPotion'])
        self.assertEqual(data['holdout'], list(range(3001, 3007)))
        self.assertFalse(original.keys() & set(data['holdout']))
        self.assertEqual([c['seed'] for c in data['cases']], [2008]+data['holdout'])
        self.assertEqual(data['metadata']['seed-2008']['potions'], data['belt'])
        self.assertEqual(data['metadata']['seed-1001']['options']['209'], 'TokeOption')
        base = data['cases'][0]
        for key,ref in [('both','base'),('empty','no_potions')]:
            self.assertEqual(base['variants'][key], original[2008]['variants'][ref])
        for c in data['cases']:
            for key, sweep in c['variants'].items():
                for order in ('variants','swapped'):
                    row = c[order][key]
                    self.assertEqual(row,study.describe_sweep(row['points']))
                    self.assertEqual(row['classification'],'rest_to_smith')
                    self.assertEqual(len(row['points']),c['max_hp'])
                    self.assertEqual(sweep['transitions'],row['transitions'])
            both,fairy,power,empty = [c['variants'][x]['first_smith_hp'] for x in ('both','fairy','power','empty')]
            self.assertLess(both,fairy)
            self.assertLess(fairy,power)
            self.assertLess(power,empty)
            if c['seed']==2008:
                self.assertEqual([both,fairy,power,empty],[30,35,48,54])

    def test_live_recheck(self):
        rows = recheck(2008,41,'no_potions')['points']
        self.assertEqual((rows['base'][1],rows['no_potions'][1]),(208,207))
        with self.assertRaises(ValueError):
            recheck(2001,41,'no_potions')
