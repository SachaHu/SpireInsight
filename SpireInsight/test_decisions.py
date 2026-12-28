"""Exercise the explanations against the bundled, real-engine episode."""

import json
import re
import unittest

from . import decisions, timeline
from .capture import observation_digest


class DecisionExplanationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = timeline.timeline()
        timeline.runtime()
        from sts_env._native import EnvEpisode

        ep = EnvEpisode(cls.data["config"], cls.data["seed"])
        cls.results = []
        for index, node in enumerate(cls.data["nodes"]):
            timeline._check_node(ep, index, node)
            cls.results.append(decisions.explain(ep, node))
            ep.step(node["chosen"])
        cls.terminal = ep.terminal

    def test_all_nodes_have_local_explanations(self):
        self.assertEqual(self.terminal, "VICTORY")
        self.assertEqual(len(self.results), 1375)
        self.assertEqual(len({n["kind"] for n in self.data["nodes"]}), 13)
        han = re.compile(r"[\u4e00-\u9fff]")
        json.dumps(self.results, allow_nan=False)
        for n, result in zip(self.data["nodes"], self.results, strict=True):
            with self.subTest(index=n["index"], kind=n["kind"]):
                for field in ("title", "context", "reason", "effect", "caution"):
                    self.assertRegex(result[field], han)
                self.assertTrue(result["effect"].startswith("事后重演"))
                self.assertEqual(set(result["labels"]), {str(o["action"]) for o in n["options"]})
                self.assertTrue(all(han.search(label) for label in result["labels"].values()))
                self.assertEqual(result["title"], result["labels"][str(n["chosen"])])
                evidence = result["evidence"]
                self.assertEqual(evidence["action"]["id"], n["chosen"])
                self.assertEqual(evidence["before"]["hp"], n["hp"])
                if n["index"] + 1 < len(self.results):
                    self.assertEqual(evidence["after"]["next_kind"], self.data["nodes"][n["index"] + 1]["kind"])
                else:
                    self.assertEqual(evidence["after"]["terminal"], "VICTORY")

    def test_random_damage_and_heart_power(self):
        for i in (38, 967, 1351):
            self.assertIn("每段随机目标", str(self.results[i]["labels"]))
        self.assertIn("死亡律动在出牌时造成 2 点", self.results[1349]["caution"])

    def test_attack_uses_target_and_visible_per_hit_damage(self):
        result = self.results[4]
        self.assertIn("痛击", result["title"])
        self.assertIn("邪教徒", result["title"])
        self.assertIn("能量 3", result["context"])
        self.assertIn("54/54 血", result["context"])
        self.assertIn("本回合费用 2", result["reason"])
        self.assertIn("生命 54→46", result["effect"])
        self.assertNotIn("54→46", result["reason"])
        self.assertEqual(result["evidence"]["action"]["damage"], {"0": 8})
        self.assertEqual(result["evidence"]["after"]["delta"]["energy"], -2)

    def test_defend_has_block_and_labels_a_real_auto_transition(self):
        result = self.results[8]
        self.assertIn("牌面格挡读数 5", result["reason"])
        self.assertIn("回合结算", result["effect"])
        self.assertIn("比现有格挡高 1 点", result["reason"])

    def test_selection_preserves_duplicate_hand_options_and_master_deck_count(self):
        combat = self.results[4]
        strikes = [label for label in combat["labels"].values() if "打出打击" in label]
        self.assertGreater(len(strikes), 1)
        self.assertEqual(len(strikes), len(set(strikes)))
        chosen = self.results[22]
        self.assertIn("相同条件 5 张", chosen["title"])
        self.assertEqual(chosen["evidence"]["action"]["card"]["same_deck_count"], 5)
        self.assertNotIn("gold", chosen["evidence"]["after"]["delta"])
        self.assertNotIn("deck_size", chosen["evidence"]["after"]["delta"])
        self.assertIn("待确认", chosen["effect"])
        finished = self.results[23]
        self.assertEqual(finished["evidence"]["after"]["delta"]["gold"], -75)
        self.assertEqual(finished["evidence"]["after"]["delta"]["deck_size"], -1)
        self.assertIn("主牌组移出打击", finished["effect"])

    def test_route_and_campfire_reasons_use_only_the_pre_action_state(self):
        route = self.results[3]
        self.assertIn("精英节点", route["reason"])
        self.assertIn("另可去", route["caution"])
        self.assertIn("邪教徒", route["effect"])
        self.assertNotIn("邪教徒", route["reason"])
        fire = self.results[92]
        self.assertIn("当前可升级 15 张牌", fire["reason"])
        self.assertIn("距满血差 2 点", fire["caution"])
        self.assertIn("虚弱和易伤层数 3→5", self.results[93]["reason"])
        self.assertIn("震荡波升级为震荡波+", self.results[94]["effect"])
        self.assertIn("下一步可选房间", self.results[95]["effect"])

    def test_action_can_disagree_with_the_preference_without_mutating_the_episode(self):
        ep = timeline.replay(92, self.data)
        original = observation_digest(ep.observation()), ep.deck(), ep.inputs(), ep.rng()
        node = {**self.data["nodes"][92], "chosen": 207, "preference_disagreement": True}
        result = decisions.explain(ep, node)
        self.assertEqual(result["title"], "休息")
        self.assertNotEqual(node["chosen"], node["preferred"])
        self.assertEqual(result["evidence"]["after"]["delta"]["hp"], 2)
        self.assertEqual(original, (observation_digest(ep.observation()), ep.deck(), ep.inputs(), ep.rng()))


if __name__ == "__main__":
    unittest.main()
