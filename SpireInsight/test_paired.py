import json
import tempfile
import unittest
from pathlib import Path
from . import timeline as t
from . import paired,batch,chains


class PairedTests(unittest.TestCase):
    def test_root_isolation_and_sampling(self):
        n=t.timeline()['nodes'][4]
        ep=t.replay(4)
        original = ep.rng()
        one=paired.run(ep,n)
        self.assertEqual(ep.rng(),original)
        alt=ep.copy()
        for i,(name,(_,_,counter)) in enumerate(alt.rng().items(),100):
            alt.set_rng(name,i,i+1,counter)
        self.assertNotEqual(original,alt.rng())
        self.assertEqual(one,paired.run(alt,n))
        self.assertEqual(len(one['pairs']),2)
        for p in one['pairs']:
            world=alt.copy()
            world.determinize(int(p['seed']))
            for side in ('a','b'):
                moves=chains.describe(p[side],world.copy())
                self.assertEqual(moves[0]['action'],one[side])
            self.assertEqual(p['a']['stop'],'next_turn')
            self.assertTrue(p['matched'])
        self.assertEqual(one['pairs'][0]['a']['end']['enemy_hp'],37)
        self.assertEqual(one['pairs'][0]['b']['end']['enemy_hp'],40)

    def test_alternatives_and_singletons(self):
        nodes=t.timeline()['nodes']
        self.assertIsNone(paired.alternative(nodes[0]))
        self.assertEqual(paired.alternative(nodes[7]),0)
        self.assertEqual(paired.alternative({**nodes[7],'chosen':0}),nodes[7]['preferred'])
        self.assertEqual(paired.run(t.replay(0),nodes[0])['pairs'],[])

    def test_checkpoint_tampering(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'a.json'
            batch.atomic(p,batch.encode({'rows':[], 'checksum':batch.digest(batch.encode([]))}))
            self.assertEqual(batch.read_chunk(p),[])
            item=json.loads(p.read_bytes())
            item['rows'].append(0)
            p.write_bytes(batch.encode(item))
            with self.assertRaises(ValueError):
                batch.read_chunk(p)
