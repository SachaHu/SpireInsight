"""Attribution regressions using the pinned engine, timeline and policy weights."""

import json
import unittest

from . import attribution, timeline
from .capture import observation_digest


class AttributionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace = timeline.timeline()

    def measure(self, index):
        node = self.trace["nodes"][index]
        episode = timeline.replay(index, self.trace)
        digest, rng = observation_digest(episode.observation()), episode.rng()
        result = attribution.analyze(episode, node)
        self.assertEqual(observation_digest(episode.observation()), digest)
        self.assertEqual(episode.rng(), rng)
        json.dumps(result, allow_nan=False)
        self.assertLessEqual(result["forward_count"], 7)
        for row in result["tests"]:
            self.assertAlmostEqual(sum(p for _, p in row["ranking"]), 1)
        return episode, node, result

    def test_map_and_card_reward_native_controls(self):
        for index, kind, preferred in ((3, "map", 207), (15, "card_reward", 121)):
            with self.subTest(kind=kind):
                episode, node, result = self.measure(index)
                self.assertEqual((node["kind"], node["preferred"], result["status"]),
                                 (kind, preferred, "measured"))
                self.assertEqual({r["changes"]["field"] for r in result["tests"]},
                                 {"hp", "upgrade", "potion"})
                for row in result["tests"]:
                    self.assertEqual((row["type"], row["comparison"]), ("game_edit", "same_actions"))
                    self.assertEqual({a for a, _ in row["ranking"]}, {o["action"] for o in node["options"]})
                upgrade = next(row for row in result["tests"] if row["changes"]["field"] == "upgrade")
                clone = episode.copy()
                clone.upgrade_card(upgrade["changes"]["slot"])
                new, options = timeline._policy(clone, clone.observation(), kind)
                self.assertEqual(upgrade["preferred"], new)
                self.assertAlmostEqual(upgrade["after"], next(
                    option["probability"] for option in options if option["action"] == preferred
                ), places=8)

    def test_engine_hp_flips_rest_and_smith_without_changing_actions(self):
        _, _, result = self.measure(92)
        low = next(row for row in result["tests"]
                   if row["changes"]["field"] == "hp" and row["changes"]["after"] < 73)
        self.assertEqual((low["changes"]["after"], low["comparison"], low["preferred"]), (36, "same_actions", 207))
        self.assertTrue(low["flipped"])
        self.assertTrue(low["shared_flipped"])
        self.assertAlmostEqual(low["before"], 0.999999982, places=7)
        self.assertLess(low["after"], 0.02)
        self.assertEqual((low["before_rank"], low["after_rank"]), (1, 2))

    def test_combat_probe_uses_the_original_legal_actions_and_real_policy(self):
        episode, node, result = self.measure(1133)
        self.assertEqual(node["kind"], "combat_turn")
        health = next(row for row in result["tests"] if row["changes"]["field"] == "hp")
        self.assertEqual((health["type"], health["comparison"], health["preferred"]),
                         ("observation_probe", "same_actions", 59))
        self.assertTrue(health["shared_flipped"])
        observation = episode.observation()
        with self.assertRaisesRegex(ValueError, "in combat"):
            episode.copy().set_hp(health["changes"]["after"])
        scalars = observation["scalars"].copy()
        scalars[0, timeline.runtime()[1].col("scalars", "hp")] = health["changes"]["after"]
        preferred, options = timeline._policy(episode, dict(observation, scalars=scalars), node["kind"])
        self.assertEqual(health["preferred"], preferred)
        self.assertEqual({a for a, _ in health["ranking"]}, {row["action"] for row in options})
        for action, probability in health["ranking"]:
            self.assertAlmostEqual(probability, next(
                row["probability"] for row in options if row["action"] == action
            ), places=8)

    def test_potion_removal_can_eliminate_the_original_action(self):
        episode, node, result = self.measure(74)
        self.assertEqual(node["preferred"], 71)
        removed = next(row for row in result["tests"] if row["changes"]["field"] == "potion")
        self.assertEqual((removed["comparison"], removed["removed_actions"], removed["after"]),
                         ("action_set_changed", [71], 0.0))
        self.assertFalse(removed["original_available"])
        self.assertTrue(removed["flipped"])
        self.assertIsNone(removed["shared_flipped"])
        self.assertIsNone(removed["after_rank"])
        edited = episode.copy()
        self.assertEqual(edited.remove_potion(0), "ColorlessPotion")
        preferred, _ = timeline._policy(edited, edited.observation(), node["kind"])
        self.assertEqual((removed["preferred"], removed["preferred_label"]), (preferred, "Feel No Pain"))

    def test_cost_edit_uses_correct_hand_slot_and_makes_a_fresh_policy_evaluation(self):
        episode, node, result = self.measure(4)
        cost = next(row for row in result["tests"] if row["changes"]["field"] == "cost")
        self.assertEqual(cost["changes"], {"field": "cost", "slot": 1, "before": 2, "after": 1})
        self.assertEqual(cost["type"], "game_edit")
        self.assertIn("Bash", cost["factor"])
        edited = episode.copy()
        edited.set_card_cost("hand", 1, 2, 1, False, True)
        preferred, options = timeline._policy(edited, edited.observation(), node["kind"])
        self.assertEqual(cost["preferred"], preferred)
        for action, probability in cost["ranking"]:
            self.assertAlmostEqual(probability, next(
                row["probability"] for row in options if row["action"] == action
            ), places=8)
        potion = next(row for row in result["tests"] if row["changes"]["field"] == "potion")
        self.assertEqual(potion["added_actions"], [{"action": 71, "label": "使用 Block Potion"}])
        self.assertEqual(potion["comparison"], "action_set_changed")
        self.assertIsNotNone(potion["shared_flipped"])

    def test_forced_decision_and_mismatched_episode(self):
        _, _, forced = self.measure(0)
        self.assertEqual((forced["status"], forced["forward_count"], forced["tests"]), ("forced", 0, []))
        root, node, _ = self.measure(3)
        edited = root.copy()
        edited.set_hp(40)
        with self.assertRaisesRegex(ValueError, "missing or changed observation"):
            attribution.analyze(edited, node)


if __name__ == "__main__":
    unittest.main()
