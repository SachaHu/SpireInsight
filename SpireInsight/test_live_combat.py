"""Steam hand-table and visible intent regressions, without opening the game."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from . import live_combat as live


class Shadow:
    def observation(self):
        return {
            'cards': {(0, 0): [1, 1, 0, 1, 0, 1, 1, -1, 0, 5, 5],
                      (0, 1): [2, 1, 1, 1, 0, 1, 1, 6, 6, -1, 0]},
            'cards_b': {(0, 0, 4): 0, (0, 1, 4): 0},
            'monsters': {(0, 1): [1, 1, 1, 6, 12, 0]},
            'hand_dmg': {(0, 1, 1): 4},
        }


class CombatCues(unittest.TestCase):
    def setUp(self):
        self.combat = dict(player=dict(energy=3, block=5),
                           hand=[dict(id='Defend_R', upgrades=0, cost=1, is_playable=True),
                                 dict(id='Strike_R', upgrades=0, cost=1, is_playable=True)],
                           monsters=[dict(current_hp=0, intent='ATTACK', move_hits=1, move_adjusted_damage=77),
                                     dict(id='FuzzyLouseNormal', current_hp=6, block=0, intent='ATTACK',
                                          move_hits=2, move_adjusted_damage=7)])
        self.gs = dict(combat_state=self.combat, relics=[], potions=[dict(id='Block Potion')])

    def cue(self, move, shadow=None):
        rec = dict(kind='COMBAT_TURN', top=1, options=[dict(action=0, input='end'), dict(action=1, input=move)])
        before = deepcopy((self.gs, rec))
        with patch.object(live, '_names', return_value=dict(card=['Defend_R','Strike_R'], monster=['FuzzyLouseNormal'])):
            lines = live.explain(shadow, self.gs, rec)
        self.assertEqual(before, (self.gs, rec))
        self.assertLessEqual(len(lines), 2)
        self.assertTrue(all(0 < len(line) <= 25 for line in lines))
        return ' '.join(lines)

    def test_visible_multihit_and_defend(self):
        line = self.cue('play 0 tn', Shadow())
        self.assertIn('来袭 14', line)
        self.assertIn('还差 9', line)
        self.assertIn('仍差 4', line)
        self.combat['player']['block'] = 10
        self.assertIn('补足缺口', self.cue('play 0 tn', Shadow()))

    def test_dome_and_unknown_intents_do_not_disclose_damage(self):
        self.gs['relics'] = [dict(id='Runic Dome')]
        for action in ('play 0 tn', 'play 1 t1', 'end', 'potion 0 tn'):
            hidden = self.cue(action, Shadow())
            self.assertIn('意图不明', hidden)
            self.assertNotIn('14', hidden)
        self.gs['relics'] = []
        self.combat['monsters'][1]['intent'] = 'DEBUG'
        self.assertIn('意图不明', self.cue('end'))
        self.combat['monsters'][1]['intent'] = 'BUFF'
        self.assertIn('未见攻击', self.cue('end'))

    def test_target_damage_requires_matching_slot(self):
        self.assertIn('目标 6 血 0 格挡，牌面每段 4', self.cue('play 1 t1', Shadow()))
        self.combat['monsters'][1]['current_hp'] = 5
        self.assertNotIn('每段', self.cue('play 1 t1', Shadow()))
        self.assertFalse(self.cue('play 1 t0'))
        self.assertFalse(self.cue('play 7 t1'))
        self.assertFalse(self.cue('pick grid 0'))

    def test_order_budget_and_potion(self):
        self.combat['hand'][1].update(id='Bash', cost=2)
        line = self.cue('play 1 t1')
        self.assertIn('易伤', line)
        self.assertIn('留 1 能量', line)
        self.combat['monsters'][1]['powers'] = [dict(id='Artifact')]
        self.assertIn('抵消', self.cue('play 1 t1'))
        self.assertIn('增加格挡', self.cue('potion 0 tn'))
        self.assertIn('腾出', self.cue('discard_potion 0'))
        self.assertIn('放弃当前可打的 2 张牌', self.cue('end'))
        self.assertEqual(live.explain(None, self.gs, {'kind':'MAP'}), [])
