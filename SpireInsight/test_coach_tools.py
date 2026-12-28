"""Regression tests for the coach's tool and data boundaries."""

import json
import unittest
from unittest.mock import patch

from . import coach_tools


class CoachToolsTest(unittest.TestCase):
    def test_context_exports_only_pre_decision_facts(self):
        trace = coach_tools.timeline.timeline()
        trace["actor"] = "supplied_actions"
        trace["secret"] = "PRIVATE_TEST_MARKER"
        trace["nodes"][92]["options"][0]["hidden"] = "PRIVATE_TEST_MARKER"
        trace["nodes"][92]["options"][0]["label"] = "PRIVATE_TEST_MARKER"
        with patch.object(coach_tools.timeline, "timeline", return_value=trace):
            context = coach_tools.context(92)
        self.assertEqual((context["hp"], context["preferred"]), (73, 208))
        self.assertEqual(context["replay_source"], "supplied_actions")
        self.assertTrue(context["can_compare"])
        self.assertEqual(set(context["options"][0]), {"action", "label", "probability"})
        self.assertEqual(
            next(row for row in context["upgradeable_cards"] if row["card_index"] == 10),
            {"card_index": 10, "card_id": "Shockwave", "upgrades": 0},
        )
        for private in ("PRIVATE_TEST_MARKER", "seed", "nodes", "chosen", "observation"):
            self.assertNotIn(private, json.dumps(context))

    def test_rejects_noninteger_and_illegal_inputs(self):
        for index, name, args in [
            (92, "unknown", {}),
            (92, "compare_actions", {"a": True, "b": 208}),
            (92, "compare_actions", {"a": 207, "b": 208, "n": 3}),
            (92, "compare_actions", {"a": 207, "b": 207}),
            (92, "compare_actions", {"a": 207, "b": 999}),
            (92, "probe_hp", {"hp": 76}),
            (92, "scan_hp", {"min_hp": 40, "max_hp": 42, "samples": 4}),
            (92, "scan_hp", {"min_hp": 20, "max_hp": 42, "samples": 9}),
            (92, "scan_hp", {"min_hp": 20, "max_hp": 76, "samples": 3}),
            (92, "probe_upgrade", {"card_index": 0, "hp": 42}),
            (92, "probe_upgrade", {"card_index": 10, "hp": 0}),
            (92, "probe_upgrade", {"card_index": 10, "hp": "42"}),
            (15, "probe_hp", {"hp": 40}),
            (-1, "probe_hp", {"hp": 40}),
            (True, "probe_hp", {"hp": 40}),
        ]:
            with self.subTest(index=index, name=name, args=args), self.assertRaises(ValueError):
                coach_tools.call(index, name, args)

    def test_real_campfire_pairs_and_hp_probe(self):
        result = coach_tools.call(92, "compare_actions", {"a": 207, "b": 208})
        self.assertEqual((result["status"], result["worlds_matched"]), ("comparable", 2))
        self.assertEqual(result["hp"]["mean_difference"], 2)
        self.assertEqual(sum(result["hp_direction_counts"].values()), 2)

        edited = coach_tools.call(92, "probe_hp", {"hp": 40})
        self.assertEqual((edited["status"], edited["hp_before"], edited["hp_after"]), ("comparable", 73, 40))
        self.assertEqual((edited["preferred_before"], edited["preferred_after"]), (208, 207))

    def test_real_hp_scan_and_card_upgrade_hold_other_features_constant(self):
        scan = coach_tools.call(92, "scan_hp", {"min_hp": 34, "max_hp": 48, "samples": 8})
        self.assertEqual(scan["status"], "comparable")
        self.assertEqual(len(scan["readings"]), 8)
        self.assertEqual(scan["observed_change_intervals"], [
            {"lower_hp": 40, "upper_hp": 42, "lower_choice": "休息", "upper_choice": "升级"},
        ])
        self.assertIn("40–42", scan["summary"])

        changed = coach_tools.call(92, "probe_upgrade", {"card_index": 10, "hp": 42})
        self.assertEqual(changed["status"], "comparable")
        self.assertEqual(changed["card"]["card_id"], "Shockwave")
        self.assertEqual((changed["hp"], changed["preferred_before"], changed["preferred_after"]), (42, 208, 207))
        self.assertIn("固定 42 血", changed["summary"])

    def test_hp_scan_reports_multiple_changes_and_ignores_mask_mismatch(self):
        legal = [{"action": 207, "label": "休息"}, {"action": 208, "label": "升级"}]
        other = [{"action": 209, "label": "回忆"}]
        node = dict(kind="campfire", replayable=True, max_hp=80, options=legal)

        class Sample:
            def observation(self):
                return {}

        values = [(207, legal), (208, legal), (207, legal), (209, other), (208, legal)]
        with (patch.object(coach_tools.timeline, "replay") as replay,
              patch.object(coach_tools.timeline, "_edited", return_value=Sample()) as edited,
              patch.object(coach_tools.timeline, "_policy", side_effect=values)):
            result = coach_tools._scan_hp(92, {}, node, 30, 38, 5)
        self.assertEqual(replay.call_count, 1)
        self.assertEqual(edited.call_count, 5)
        self.assertEqual(result["status"], "insufficient")
        self.assertEqual(result["readings"][3]["preferred"], None)
        self.assertEqual(
            [(row["lower_hp"], row["upper_hp"]) for row in result["observed_change_intervals"]],
            [(30, 32), (32, 34)],
        )

    def test_incomparable_pairs_do_not_export_partial_outcome(self):
        result = {
            "alignment": {
                "strict": True,
                "pairs": [
                    {"world": "PRIVATE_TEST_MARKER", "reason": "遭遇不同或缺失"},
                    {"world": "PRIVATE_TEST_MARKER", "reason": None, "hp": 5},
                ],
                "hp": {"paired": 1, "a": 70, "b": 65, "mean_difference": 5},
            },
            "data": "PRIVATE_TEST_MARKER",
        }
        with patch.object(coach_tools.timeline, "compare", return_value=result) as compare:
            evidence = coach_tools.call(92, "compare_actions", {"a": 207, "b": 208})
        compare.assert_called_once_with(92, 207, 208, 2, short=True)
        self.assertEqual((evidence["status"], evidence["worlds_matched"]), ("insufficient", 1))
        self.assertEqual(evidence["excluded_counts"], {"遭遇不同或缺失": 1})
        self.assertIsNone(evidence["hp"])
        self.assertIsNone(evidence["hp_direction_counts"])
        self.assertNotIn("PRIVATE_TEST_MARKER", json.dumps(evidence))
