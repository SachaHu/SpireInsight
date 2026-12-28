import json
import os
import sys
import unittest
from unittest.mock import patch
from SpireInsight.lab import ROOT, archive, read, scan
from SpireInsight.teach import explain, validate


class LabTests(unittest.TestCase):
    def test_archive(self):
        curves = archive()['curves']
        for k, rows in read(ROOT/'upgrades.json').items():
            for row, point in zip(rows,curves[k],strict=True):
                self.assertEqual(row[:2], point[:2])
                self.assertAlmostEqual(row[2],point[2],places=6)
        for hp,row in read(ROOT/'experiment.json')['sweep'].items():
            p = curves['base'][int(hp)-1]
            self.assertEqual(row[0],p[1])
            self.assertAlmostEqual(row[1],p[2],places=6)
            self.assertAlmostEqual(sum(p[2:]),1)
        for k,expected in [('base',41),('Defend_R',38),('Shockwave',44)]:
            self.assertEqual([b[0] for a,b in zip(curves[k],curves[k][1:]) if a[1]!=b[1]],[expected])

    def test_invalid(self):
        for card in (-1,True,0,16):
            with self.assertRaises(ValueError):
                scan(card)

    def test_teaching(self):
        with patch.dict(os.environ, SPIRE_LESSON_COMMAND=''):
            facts = explain(41,10)['statements']
        self.assertEqual(facts[0]['evidence']['pairs'][0][1][0],44)
        order = [x['id'] for x in facts]
        for fake in ['seed-666','胜率为 56%','所有篝火 41 血升级','单局证明因果','首选 99%','limits']:
            with self.assertRaises(ValueError):
                validate([fake]+order[1:],facts)
        command = [sys.executable,'-c','import json,sys; print(json.dumps([x["id"] for x in json.load(sys.stdin)["facts"]]))']
        with patch.dict(os.environ, SPIRE_LESSON_COMMAND=json.dumps(command), PYTHONUTF8='1'):
            result = explain(40)
        self.assertEqual(result['mode'],'local_outline')
        self.assertIn('休息', result['statements'][0]['text'])
