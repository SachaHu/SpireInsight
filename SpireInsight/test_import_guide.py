import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from . import alignment, batch, coach, import_guide, runbook, server


class Imported(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.log=[207,209,207,207,0,0,0,0,0]
        cls.tmp=tempfile.TemporaryDirectory(dir=batch.HERE.parent/'private')
        cls.path=Path(cls.tmp.name)
        path=cls.path/'timeline.json'
        batch.atomic(path,batch.encode(runbook.reconstruct(42,cls.log)))
        coach.build(path,cls.path/'coach.json.gz',1)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def payload(self):
        with patch('SpireInsight.notebook.lessons',side_effect=AssertionError('demo notes leaked')),\
             patch('SpireInsight.brief.enrich',side_effect=AssertionError('demo studies leaked')):
            return json.loads(gzip.decompress(server.review_payload(self.path)[1]))

    def test_same_seed_different_actions(self):
        import_guide.prepare(self.path)
        x=self.payload()
        self.assertEqual(x['notes'],{})
        self.assertEqual(x['trace']['actor'],'supplied_actions')
        g=x['guide']
        self.assertNotIn('warning',g)
        self.assertNotIn('holdout',g['even'])
        self.assertTrue(g['reading'][0]['disagreement'])
        self.assertEqual(x['report']['rows'][4]['experiment']['b'],9)
        self.assertFalse(any('shop' in v or 'deep' in v for v in g['items']))

    def test_stale_and_partial(self):
        file=self.path/import_guide.FILE
        for bad in (b'{',batch.encode({'binding':{},'data':{}}),batch.encode({'binding':None})):
            batch.atomic(file,bad)
            g=self.payload()['guide']
            self.assertIn('warning',g)
            self.assertNotIn('even',g)
            self.assertTrue(g['extended'])
            for audit in g['extended'].values():
                self.assertTrue(audit['strict'])
            self.assertTrue(g['reading'])
        import_guide.prepare(self.path)
        doc=json.loads(file.read_bytes())
        doc['data']['checksum']='changed'
        batch.atomic(file,batch.encode(doc))
        self.assertIn('warning',self.payload()['guide'])

    def test_different_floor_is_never_a_health_gap(self):
        trace,report=coach.load(batch.HERE)
        result=next(r for r in report['longer']['results'] if r['index']==314)
        view=alignment.check(result)
        self.assertEqual(view['hp']['paired'],0)
        self.assertIsNone(view['hp']['mean_difference'])
        self.assertTrue(all(p['reason']=='战后楼层不同' for p in view['pairs']))

    def test_legacy_without_attachment_and_no_simulator(self):
        trace,report=coach.load(batch.HERE)
        with patch.object(coach,'load',return_value=(trace,report)), \
             patch.object(alignment,'generate',side_effect=AssertionError('unexpected replay')):
            _,raw=server.review_payload(self.path/'missing')
        payload=json.loads(gzip.decompress(raw))
        self.assertIn('warning',payload['guide'])
        for entry in payload['report']['longer']['results']:
            hp=entry['summary']['endpoint_hp']
            self.assertEqual(hp['paired'],0)
            self.assertIsNone(hp['mean_difference'])
            self.assertFalse(hp['reliable'])

    def test_cached_world_and_exit_must_match(self):
        from . import horizon
        _,report=coach.load(batch.HERE)
        audit=horizon.archived(report)['extended']['71']
        entry=next(x for x in report['longer']['results'] if x['index']==71)
        for field in ('kind','turn','enemy','path'):
            pair=audit['pairs'][0]
            changed=dict(pair,a=dict(pair['a'],**{field:999}))
            with self.assertRaises(ValueError):
                alignment.check(entry,saved=dict(audit,pairs=[changed]+audit['pairs'][1:]))
        with self.assertRaises(ValueError):
            alignment.check(entry,saved=dict(audit,pairs=audit['pairs'][::-1]))

    def test_unsupported_engine_action(self):
        trace=runbook.t.timeline()
        ep=runbook.t.replay(14,trace)
        self.assertIn(106,dict(ep.engine_actions()))
        with self.assertRaisesRegex(ValueError,'outside supported'):
            runbook.reconstruct(42,[n['chosen'] for n in trace['nodes'][:14]]+[106])
