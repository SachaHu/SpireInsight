"""Regression and artifact checks for the real-model campfire study."""

import json
import math
import unittest
from copy import deepcopy

from . import study


def resolve_pointer(document, pointer):
    value = document
    for token in pointer.split("/")[1:]:
        key = token.replace("~1", "/").replace("~0", "~")
        value = value[int(key)] if isinstance(value, list) else value[key]
    return value


class StudyEvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((study.HERE / "study.json").read_text(encoding="utf-8"))
        cls.cases = {case["id"]: case for cohort in cls.data["cohorts"].values() for case in cohort["cases"]}

    def test_seed_split_grid_and_statistics(self):
        discovery = self.data["cohorts"]["discovery"]
        holdout = self.data["cohorts"]["holdout"]
        self.assertFalse(set(discovery["seeds"]) & set(holdout["seeds"]))
        self.assertNotIn(42, discovery["seeds"] + holdout["seeds"])
        for name, cohort in self.data["cohorts"].items():
            self.assertEqual(cohort["seeds"], list(study.COHORTS[name]))
            self.assertCountEqual(cohort["seeds"], [row["seed"] for row in cohort["cases"] + cohort["excluded"]])
            self.assertEqual(study.summarize_cases(cohort["cases"]), self.data["summary"][name])
            for case in cohort["cases"]:
                for variant, sweep in case["variants"].items():
                    with self.subTest(case=case["id"], variant=variant):
                        points = sweep["points"]
                        self.assertEqual(len(points), case["max_hp"])
                        self.assertEqual(study.describe_sweep(points), sweep)
                        for hp, action, p_rest, p_smith in points:
                            self.assertIn(action, case["legal_actions"])
                            self.assertGreaterEqual(p_rest, 0)
                            self.assertGreaterEqual(p_smith, 0)
                            self.assertLessEqual(p_rest + p_smith, 1 + 1e-12)
        self.assertEqual(sum(summary["point_count"] for summary in self.data["summary"].values()), 6994)

    def test_declared_boundaries_and_counterexamples(self):
        r41 = self.data["summary"]["holdout"]["rule_41"]
        self.assertEqual((len(r41["non_rest_at_40"]), len(r41["non_smith_at_41"])), (4, 7))
        self.assertEqual(r41["local_matches"], ["seed-2001"])
        variants = self.cases["seed-1012"]["variants"]
        self.assertEqual([(row["hp"], row["from"], row["to"]) for row in variants["base"]["transitions"]],
                         [(28, study.SMITH, study.REST), (42, study.REST, study.SMITH)])
        self.assertEqual(variants["no_potions"]["classification"], "rest_to_smith")
        self.assertEqual(self.cases["seed-1001"]["variants"]["base"]["transitions"],
                         [{"hp": 39, "from": study.REST, "to": 209}])
        for case_id, intervention, thresholds in (
            ("seed-2008", "no_potions", (30, 54)),
            ("seed-2003", "no_potions", (29, 28)),
            ("seed-2010", "defend", (46, 49)),
        ):
            with self.subTest(case=case_id):
                variants = self.cases[case_id]["variants"]
                self.assertEqual(tuple(variants[key]["first_smith_hp"] for key in ("base", intervention)),
                                 thresholds)

    def test_evidence_pointers_and_pairing(self):
        self.assertEqual(study.make_findings(self.data), self.data["findings"])
        self.assertGreaterEqual(len(self.data["findings"]), 8)
        for finding in self.data["findings"]:
            for row in finding["evidence"]:
                referred = resolve_pointer(self.data, row["pointer"])
                if "hp" in row:
                    self.assertEqual(referred[0], row["hp"])
        for group in self.data["rollouts"]:
            self.assertEqual(study.summarize_pairs(group["pairs"]), group["summary"])
            self.assertEqual([pair["seed"] for pair in group["pairs"]], list(study.WORLD_SEEDS))
            for pair in group["pairs"]:
                self.assertNotIn("error", pair)
                self.assertEqual(set(pair["branches"]), {"rest", "smith"})
                self.assertEqual(pair["full"], pair["seed"] in group["full_worlds"])
                for label, action in (("rest", study.REST), ("smith", study.SMITH)):
                    branch = pair["branches"][label]
                    self.assertEqual(branch["actions"][0], branch["action"])
                    self.assertEqual(branch["action"], action)
                    self.assertIn(branch["value_estimate"]["why"], {"map", "turn", "end"})
                    self.assertTrue(0 <= branch["value_estimate"]["p"] <= 1)
                    if branch["outcome"]["stop"] == "next_combat_cleared":
                        self.assertIsNone(branch["outcome"]["heart_win"])
        base = self.data["rollouts"][0]
        self.assertEqual(len(base["summary"]["full_run_pairs"]), 1)
        for branch in base["pairs"][0]["branches"].values():
            self.assertEqual(branch["outcome"]["stop"], "terminal")
            self.assertIsNone(branch["outcome"]["hp"])

    def test_resume_keeps_a_cut_and_rejects_incompatible_records(self):
        study.validate_resume(self.data, "1.8.1")
        different = deepcopy(self.data)
        different["design"]["max_prefix_steps"] += 1
        with self.assertRaisesRegex(ValueError, "sweep design"):
            study.validate_resume(different, "1.8.1")
        cut = deepcopy(self.data["rollouts"][0]["pairs"][0])
        self.assertTrue(study.cached_pair_usable(cut, full=True))
        self.assertFalse(study.cached_pair_usable(cut, full=False))
        result = cut["branches"]["smith"]["outcome"]
        result.update({"stop": "cut", "cut": "step_limit", "terminal": None, "heart_win": None})
        self.assertTrue(study.cached_pair_usable(cut, full=True))
        self.assertEqual(study.summarize_pairs([cut])["full_run_pairs"], [])
        result.update({"stop": "terminal", "heart_win": True})
        self.assertFalse(study.cached_pair_usable(cut, full=True))
        self.assertEqual(study.summarize_pairs([cut])["full_run_pairs"], [])
        cut["branches"]["smith"]["error"] = "engine error"
        self.assertFalse(study.cached_pair_usable(cut, full=True))


@unittest.skipUnless((study.ROOT / "models/pi3c10/agent.npz").is_file(), "local model absent")
class StudyRuntimeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        study.load_runtime()
        data = json.loads((study.HERE / "study.json").read_text(encoding="utf-8"))
        cls.cases = {case["id"]: case for cohort in data["cohorts"].values() for case in cohort["cases"]}
        cls.rollouts = data["rollouts"]

    def test_all_archived_roots_use_the_recorded_rest_and_smith_seats(self):
        for case in self.cases.values():
            with self.subTest(case=case["id"]):
                root = study.replay_case(case)
                for variant in case["variants"]:
                    episode = study.edit(root, variant, case["defend_index"])
                    for hp in (1, case["max_hp"]):
                        episode.set_hp(hp)
                        obs = episode.observation()
                        mask = study.network_mask(episode, obs["mask"][0])
                        self.assertTrue(study.rest_and_smith(obs, mask))

    def test_edit_replay_and_same_visible_point_after_determinization(self):
        for case_id, variant, hp in (("seed-2008", "no_potions", 41), ("seed-2010", "defend", 46)):
            with self.subTest(case=case_id):
                case = self.cases[case_id]
                root = study.replay_case(case)
                original_rng = root.rng()
                world = study.World(root, study.WORLD_SEEDS[0]).base
                self.assertNotEqual(world.rng(), original_rng)
                for condition in ("base", variant):
                    episode = study.edit(world, condition, case["defend_index"])
                    episode.set_hp(hp)
                    actual = study.point(episode)
                    expected = case["variants"][condition]["points"][hp - 1]
                    self.assertEqual(actual[:2], expected[:2])
                    self.assertTrue(all(math.isclose(a, b, abs_tol=1e-7, rel_tol=0)
                                        for a, b in zip(actual[2:], expected[2:], strict=True)))
                self.assertEqual(root.rng(), original_rng)
                self.assertEqual(study.obs_digest(root.observation()), case["observation_digest"])

    def test_recorded_full_run_actions_reach_the_stored_terminal(self):
        group = self.rollouts[0]
        world_row = group["pairs"][0]
        case = self.cases[group["case_id"]]
        root = study.replay_case(case)
        world = study.World(root, world_row["seed"]).base
        edited = study.edit(world, group["variant"], case["defend_index"])
        edited.set_hp(group["hp"])
        for label, branch in world_row["branches"].items():
            with self.subTest(branch=label):
                episode = edited.copy()
                for action in branch["actions"]:
                    obs = episode.observation()
                    self.assertTrue(study.network_mask(episode, obs["mask"][0])[action])
                    act, floor = study.read_scalars(obs, "act", "floor")
                    episode.step(action)
                self.assertTrue(episode.done)
                self.assertFalse(episode.truncated)
                outcome = branch["outcome"]
                self.assertEqual((act, floor), (outcome["act"], outcome["floor"]))
                self.assertEqual(episode.terminal, outcome["terminal"])
                self.assertEqual(study.won(episode.terminal, act, "heart"), outcome["heart_win"])


if __name__ == "__main__":
    unittest.main()
