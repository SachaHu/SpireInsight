"""Whole-run strategy regressions with the real offline replay."""

import json
import unittest
from collections import Counter
from copy import deepcopy
from unittest.mock import patch

from . import strategy, timeline


class StrategyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace = timeline.timeline()
        with patch.object(timeline, "_policy", side_effect=AssertionError("strategy reran inference")):
            cls.report = strategy.summarize(cls.trace)

    def test_report_is_serializable_and_summarizes_all_four_acts(self):
        self.assertEqual(json.loads(json.dumps(self.report, allow_nan=False)), self.report)
        self.assertEqual((self.report["seed"], self.report["steps"], self.report["terminal"],
                          self.report["win"], self.report["verification"]["nodes"]),
                         (42, 1375, "VICTORY", True, 1375))
        acts = self.report["acts"]
        self.assertEqual([act["act"] for act in acts], [1, 2, 3, 4])
        self.assertEqual([len(act["combats"]) for act in acts], [10, 9, 11, 2])
        self.assertEqual([act["entry"]["node"] for act in acts], [0, 251, 598, 1228])
        self.assertEqual([act["exit"]["max_hp"] for act in acts], [75, 87, 135, 143])
        self.assertEqual([act["minimum"]["hp"] for act in acts], [44, 60, 75, 56])
        for act in acts:
            with self.subTest(act=act["act"]):
                deck = act["deck"]
                size = {key: sum(item["count"] for item in rows) for key, rows in deck.items()}
                self.assertEqual(size["entry"] + size["added"] - size["removed"], size["exit"])
                self.assertEqual(size["exit"], act["exit"]["deck_size"])

    def test_deck_changes_distinguish_reward_upgrade_removal_and_relic(self):
        act1, act2, *_ = self.report["acts"]
        added = next(row for row in act1["deck"]["added"] if row["node"] == 15)
        self.assertEqual((added["card"], added["evidence"]), ("Shockwave", [15, 16]))
        upgraded = next(row for row in act1["deck"]["upgraded"] if row["node"] == 94)
        self.assertEqual((upgraded["card"], upgraded["before"], upgraded["after"], upgraded["evidence"]),
                         ("Shockwave", 0, 1, [92, 93, 94, 95]))
        removed = next(row for row in act2["deck"]["removed"] if row["node"] == 310)
        self.assertEqual((removed["card"], removed["evidence"]), ("Regret", [308, 309, 310, 311]))
        relic = next(row for row in act2["relics"] if row["node"] == 595)
        self.assertEqual((relic["name"], relic["removed"], relic["added"], relic["evidence"]),
                         ("Pandora's Box", 7, 7, [595, 596, 597]))
        self.assertEqual(sum(act["card_rewards"]["taken"] + act["card_rewards"]["skipped"] +
                             act["card_rewards"]["other"] for act in self.report["acts"]), 28)

    def test_route_keys_elite_and_real_potion_slots(self):
        first, second, third, fourth = self.report["acts"]
        self.assertEqual(first["route"]["elite_nodes"], [73, 158, 197])
        burning = next(row for row in third["route"]["rooms"] if row["symbol"] == "EMERALD")
        self.assertEqual((burning["node"], burning["entry_node"], burning["actual_room"]),
                         (887, 888, "ELITE"))
        self.assertEqual({row["key"]: row["node"] for act in (second, third) for row in act["route"]["keys"]},
                         {"sapphire_key": 383, "emerald_key": 938, "ruby_key": 1071})
        swap = [row for row in third["potions"]["events"] if row["node"] == 670]
        self.assertEqual([(row["kind"], row["slot"], row["potion"]) for row in swap],
                         [("discarded", 1, "Dexterity Potion"), ("acquired", 1, "LiquidMemories")])
        uses = [row for row in fourth["potions"]["events"] if row["kind"] == "used"]
        self.assertEqual([(row["node"], row["slot"], row["turn"]) for row in uses], [(1292, 1, 1), (1347, 2, 6)])

    def test_combat_pressure_and_timing_reference_observable_nodes(self):
        *_, third, fourth = self.report["acts"]
        self.assertEqual([fight["floor"] for fight in third["combats"] if fight["room"] == "BOSS"], [50, 51])
        heart = fourth["combats"][-1]
        self.assertEqual((heart["enemies"], heart["entry"]["hp"], heart["minimum"]["hp"],
                          heart["end_reason"], heart["end"]), (["CorruptHeart"], 143, 56, "terminal", None))
        self.assertEqual((heart["largest_drop"]["node"], heart["largest_drop"]["after_node"],
                          heart["largest_drop"]["hp"]), (1307, 1308, 66))
        recovery = next(row for row in self.report["lessons"] if row["topic"] == "recovery")
        self.assertEqual((recovery["timing"], recovery["evidence"]), ("retrospective", [1346, 1347]))
        lessons = self.report["lessons"] + self.report["highlights"]
        for act in self.report["acts"]:
            lessons += act["lessons"]
        timing = Counter(row["timing"] for row in lessons)
        self.assertGreater(timing["at_decision"], 0)
        for row in lessons:
            self.assertTrue(row["evidence"])
            self.assertTrue(all(0 <= index < 1375 for index in row["evidence"]))
            if row["timing"] == "at_decision":
                self.assertEqual(len(row["evidence"]), 1)
                self.assertIn(self.trace["nodes"][row["evidence"][0]]["kind"], ("map", "campfire"))

    def test_rejects_tampered_transitions_and_terminal_metadata(self):
        data = deepcopy(self.trace)
        data["nodes"][3]["hp"] += 1
        with self.assertRaisesRegex(ValueError, "decision 3.*resources"):
            strategy.summarize(data)
        data["nodes"][3]["hp"] -= 1
        data["win"] = False
        with self.assertRaisesRegex(ValueError, "terminal outcome differs"):
            strategy.summarize(data)


if __name__ == "__main__":
    unittest.main()
