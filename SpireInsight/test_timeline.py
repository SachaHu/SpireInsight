"""Timeline regressions with the real offline simulator and model exports."""

import json
import unittest
from unittest.mock import patch

from . import timeline as replay_tool
from .capture import observation_digest


class TimelineTest(unittest.TestCase):
    def test_complete_trace_and_known_campfire(self):
        data = replay_tool.timeline()
        self.assertEqual((data["source"], data["seed"], data["steps"], data["terminal"]),
                         ("offline_model", 42, 1375, "VICTORY"))
        baseline = json.loads((replay_tool.HERE.parent / "experiment.json").read_text())
        self.assertEqual([n["chosen"] for n in data["nodes"][:92]], baseline["prefix"])
        fire = data["nodes"][92]
        self.assertEqual((fire["kind"], fire["floor"], fire["hp"], fire["max_hp"], fire["deck_size"]),
                         ("campfire", 7, 73, 75, 16))
        self.assertFalse(fire["preference_disagreement"])
        self.assertFalse(any(n["branchable"] and len(n["options"])<2 for n in data["nodes"]))
        self.assertEqual(fire["value"]["status"], "missing")
        last = data["nodes"][-1]
        ep = replay_tool.replay(last["index"], data)
        final = replay_tool._rollout(ep.copy(), last["chosen"], False, 1)
        self.assertTrue(final["won"])
        self.assertIsNone(final["value"]["probability"])
        self.assertEqual(final["value"]["cut"], "terminal_before_estimate")
        self.assertTrue(ep.step(last["chosen"]))
        self.assertEqual(replay_tool._finish(ep, last["act"]), ("VICTORY", None, True))

    def test_missing_state_wrong_mask_and_runtime_are_detected(self):
        data = replay_tool.timeline()
        data["nodes"][3]["options"].reverse()
        with self.assertRaisesRegex(ValueError, "decision 3.*policy mask disagree"):
            replay_tool.replay(15, data)
        data["nodes"][3]["options"].reverse()
        data["nodes"][3]["options"][0]["probability"] += 0.1
        with self.assertRaisesRegex(ValueError, "recorded policy differs"):
            replay_tool.replay(3, data)
        data["nodes"][3]["options"][0]["probability"] -= 0.1
        data["nodes"][3].pop("observation")
        with self.assertRaisesRegex(ValueError, "decision 3.*missing or changed observation"):
            replay_tool.replay(15, data)
        data["runtime"]["model_sha256"] = "different"
        with self.assertRaisesRegex(ValueError, "runtime mismatch"):
            replay_tool.replay(15, data)

    def test_hidden_stream_changes_are_erased_before_both_actions(self):
        root = replay_tool.replay(92)
        edited = replay_tool._edited(root, "campfire", 40, 10)
        self.assertEqual(root.deck()[10]["upgrades"], 0)
        self.assertEqual(edited.deck()[10]["upgrades"], 1)
        self.assertEqual(replay_tool._scalars(root.observation(), ("hp",)), {"hp": 73})
        alternative = edited.copy()
        for j, (name, (_, _, counter)) in enumerate(alternative.rng().items(), 100):
            alternative.set_rng(name, j, j + 1, counter)
        self.assertNotEqual(edited.rng(), alternative.rng())
        self.assertEqual(observation_digest(edited.observation()), observation_digest(alternative.observation()))
        original_rng = edited.rng()
        pair = replay_tool._world(edited, 101, 207, 208, True, replay_tool.SHORT_STEPS)
        reverse = replay_tool._world(alternative, 101, 208, 207, True, replay_tool.SHORT_STEPS)
        self.assertEqual(edited.rng(), original_rng)
        self.assertEqual(pair["a"], reverse["b"])
        self.assertEqual(pair["b"], reverse["a"])
        self.assertEqual([pair[side]["stop"] for side in ("a", "b")], ["combat_end", "combat_end"])

    def test_short_pair_and_value_are_distinct(self):
        result = replay_tool.compare(92, 207, 208, 2, hp=40, short=True)
        self.assertEqual((result["preferred"], result["horizon"], result["requested"]), (207, "combat", 2))
        self.assertEqual(result["seeds"], [p["seed"] for p in result["pairs"]])
        summary = result["summary"]
        self.assertEqual((summary["paired"], summary["cut"], summary["win_a"], summary["win_b"]),
                         (2, 0, None, None))
        self.assertEqual(summary["value"]["paired"], 2)
        self.assertTrue(result["alignment"]["strict"])
        self.assertEqual(summary["endpoint_hp"],result["alignment"]["hp"])
        self.assertEqual(summary["endpoint_hp"]["mean_difference"], 22)
        self.assertFalse(summary["endpoint_hp"]["reliable"])
        self.assertEqual(summary["resources"][-1]["floor"], 8)

    def test_missing_estimation_and_step_limit_do_not_become_outcome(self):
        ep = replay_tool.replay(92)
        with patch.object(replay_tool, "critic", return_value=None):
            pair = replay_tool._world(ep, 101, 207, 208, False, 1)
        for side in ("a", "b"):
            self.assertEqual(pair[side]["cut"], "step_limit")
            self.assertEqual(pair[side]["value"]["status"], "missing")
            self.assertIsNone(pair[side]["value"]["probability"])
            self.assertIsNone(pair[side]["won"])
        stats = replay_tool._summary([pair], False)
        self.assertEqual((stats["paired"], stats["cut"], stats["value"]["paired"]), (0, 1, 0))
        self.assertIsNone(stats["win_a"])
        self.assertIsNone(stats["value"]["a"])

    def test_route_and_card_reward_use_same_comparison(self):
        for index, a, b, kind in ((3, 207, 208, "map"), (15, 121, 240, "card_reward")):
            with self.subTest(index=index):
                result = replay_tool.compare(index, a, b, 1, short=True)
                self.assertEqual(result["kind"], kind)
                self.assertEqual(result["summary"]["paired"], 1)
                self.assertEqual([result["pairs"][0][side]["actions"][0] for side in ("a", "b")], [a, b])
        with self.assertRaisesRegex(ValueError, "only at a campfire"):
            replay_tool.compare(3, 207, 208, 1, hp=40)
        with self.assertRaisesRegex(ValueError, "policy mask"):
            replay_tool.compare(92, 0, 208, 1)


if __name__ == "__main__":
    unittest.main()
