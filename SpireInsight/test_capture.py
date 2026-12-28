"""Exercise the capture CLI with the real pi3c10 in independent Python processes."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from .capture import ROOT, Runtime, continue_policy, read_json

STEAM_REPO = ROOT / "private" / "steam-advisor-1.1.0"
STEAM_RUNTIME = ROOT / "private" / "steam-runtime"


class CaptureTest(unittest.TestCase):
    node = "act1-floor7-campfire"

    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.directory = Path(directory.name)
        cls.bundle = cls.directory / "campfire.json"
        cls.call("import", ROOT / "experiment.json", cls.bundle)

    @classmethod
    def call(cls, *args, error=None):
        env = {**os.environ, "PYTHONPATH": str(ROOT), "OPENBLAS_NUM_THREADS": "1"}
        process = subprocess.run(
            [sys.executable, "-m", "SpireInsight.capture", *map(str, args)],
            cwd=cls.directory,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )
        if error is not None:
            assert process.returncode == 2, (process.stdout, process.stderr)
            assert error in process.stderr, process.stderr
            return None
        assert process.returncode == 0, process.stderr
        return json.loads(process.stdout)

    def test_replay_and_intervention_in_fresh_processes(self):
        baseline = self.call("replay", self.bundle, self.node)
        capture = json.loads(self.bundle.read_text(encoding="utf-8"))
        self.assertEqual(len(capture["recovery"]["actions"]), 92)
        self.assertEqual(baseline["source"], "offline-simulator")
        self.assertEqual((baseline["state"]["hp"], baseline["state"]["max_hp"]), (73, 75))
        self.assertEqual(len(baseline["state"]["deck"]), 16)
        self.assertEqual(baseline["state"]["mask"], [207, 208, 209])
        self.assertEqual(baseline["maximum_error"], {"logit": 0, "probability": 0})
        self.assertIsNone(baseline["first_divergence"])
        self.assertIsNone(baseline["player_action"])
        for hp, action, p in ((40, 207, 0.561766), (41, 208, 0.6257)):
            with self.subTest(hp=hp):
                delta = self.call("intervene", self.bundle, self.node, "--hp", hp, "--world", 101, "--steps", 12)
                self.assertEqual(delta["original_policy"], baseline["policy"])
                self.assertEqual(delta["modified_policy"]["preferred"], action)
                candidate = next(row for row in delta["modified_policy"]["candidates"] if row["action"] == action)
                self.assertAlmostEqual(candidate["probability"], p, places=4)
                self.assertEqual(delta["branches"]["modified"]["actions"][0], action)
                self.assertTrue(delta["original_unchanged"])
        self.assertEqual(self.call("replay", self.bundle, self.node), baseline)

    def test_corrupt_capture_fails_at_the_first_check(self):
        variants = [
            ("Version mismatch at engine", lambda b: b["runtime"].update(engine="0.0.0")),
            ("Truncated or extended action prefix", lambda b: b["recovery"]["actions"].pop()),
            ("Illegal action 999 at prefix step 0", lambda b: b["recovery"]["actions"].__setitem__(0, 999)),
            ("First divergence at prefix step 3", lambda b: b["recovery"]["checkpoints"].__setitem__(3, "")),
            ("Missing prefix checkpoints", lambda b: b["recovery"].pop("checkpoints")),
            ("First divergence at decision RNG streams", lambda b: b["recovery"].update(rng={})),
        ]
        for i, (error, mutate) in enumerate(variants):
            with self.subTest(error=error):
                bundle = json.loads(self.bundle.read_text(encoding="utf-8"))
                mutate(bundle)
                path = self.directory / f"invalid{i}.json"
                path.write_text(json.dumps(bundle), encoding="utf-8")
                self.call("replay", path, self.node, error=error)

    def test_illegal_intervention(self):
        self.call("intervene", self.bundle, self.node, "--hp", 76, "--world", 101, error="HP must be between")
        self.call("intervene", self.bundle, self.node, "--hp", 40, "--world", 101, "--force", 1,
                  error="Illegal forced action 1")

    def test_terminal_continuation_reports_the_outcome(self):
        repo = ROOT / "Apotheosis-1.8.1"
        runtime = Runtime(repo, repo / "models" / "pi3c10")
        baseline = read_json(ROOT / "experiment.json")
        episode = runtime.episode(baseline["config"], baseline["seed"])
        for action in baseline["prefix"]:
            episode.step(action)
        episode.set_hp(40)
        pair = read_json(ROOT / "full-pair.json")
        episode.determinize(pair["world"])
        actions = pair["outcomes"]["rest"]["actions"]
        for action in actions[:-1]:
            episode.step(action)
        floor = int(episode.observation()["scalars"][0, 3])
        result = continue_policy(episode, runtime, actions[-1], 1)
        self.assertEqual(result, {"actions": actions[-1:], "stop": "terminal", "terminal": "VICTORY",
                                  "floor": floor, "hp": None})


@unittest.skipUnless(
    (STEAM_REPO / "steam-advisor" / "live.py").is_file() and STEAM_RUNTIME.is_dir(),
    "Steam Advisor source checkout and isolated wheel are absent",
)
class SteamProtocolTest(unittest.TestCase):
    def test_actual_bridge_callbacks_with_a_synthetic_game(self):
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join((str(STEAM_RUNTIME), str(ROOT))),
            "OPENBLAS_NUM_THREADS": "1",
        }
        with tempfile.TemporaryDirectory() as temp:
            cwd = Path(temp)

            def call(module, *args, error=None, run_env=env):
                process = subprocess.run(
                    [sys.executable, "-X", "utf8", "-m", module, *map(str, args)],
                    cwd=cwd,
                    env=run_env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=40,
                )
                self.assertEqual(process.returncode, 2 if error else 0, process.stdout + process.stderr)
                if error:
                    self.assertIn(error, process.stderr)
                return process.stdout

            fixture = cwd / "fixture"
            capture = Path(call("SpireInsight.capture_steam", STEAM_REPO, fixture).strip())
            bundle = cwd / "capture.json"
            command = "SpireInsight.capture"
            call(command, "--repo", STEAM_REPO, "import", capture, bundle, "--source", "steam")
            data = json.loads(bundle.read_text(encoding="utf-8"))
            node = data["node"]["id"]
            self.assertEqual(data["node"]["decision"], 92)
            self.assertEqual(data["recovery"]["snapshot"]["base"], None)
            original = json.loads(call(command, "--repo", STEAM_REPO, "replay", bundle, node))
            self.assertEqual(original["source"], "steam-protocol-fixture")
            self.assertEqual(original["state"]["hp"], 73)
            self.assertEqual(original["policy"]["preferred"], 208)
            self.assertEqual(original["player_action"]["action"], 207)
            self.assertEqual(original["maximum_error"], {"probability": 0, "logit": 0})
            self.assertIn("map_node", original["game_state_comparison"]["matched_fields"])
            self.assertEqual(original["game_state_comparison"]["mirrored_policy_mask"], [207, 208, 209])
            self.assertEqual(original["async_values"]["state"], "not-started")
            # Reconstruct in the fork process so its native module never mixes with 1.8.1.
            subprocess.run([sys.executable, "-c", """
from SpireInsight.capture import Runtime, read_json, state_summary
from SpireInsight.capture_steam import restore, compare_visible_state
from pathlib import Path
import sys
repo = Path(sys.argv[1])
rt = Runtime(repo, repo/'models/pi3c10')
from sts_bridge.translate import to_command
data = read_json(sys.argv[2])
ep = restore(rt, data['recovery'])
ep.clear_potions()
assert ep.obtain_potion('BloodPotion')
game = data['node']['game_state']
game['potions'] = ['BloodPotion'] + ['Potion Slot']*(len(game['potions'])-1)
game['available_commands'].append('potion')
state = state_summary(ep)
rows = [dict(action=a, input=i, command=to_command(i,'CAMPFIRE',{},{}),
             masked=a not in state['mask'], override=False) for a,i in state['legal_inputs']]
assert any(r['command']=='potion use 0' for r in rows)
compare_visible_state(ep, rt, game, rows)
""", str(STEAM_REPO), str(bundle)], cwd=cwd, env=env, check=True, timeout=40)
            modified = json.loads(call(command, "--repo", STEAM_REPO, "intervene", bundle, node,
                                       "--hp", 40, "--world", 101))
            self.assertTrue(modified["original_unchanged"])
            self.assertEqual(modified["modified_policy"]["preferred"], 207)
            local_env = {**env, "PYTHONPATH": str(ROOT)}
            call(command, "replay", bundle, node, error="Version mismatch at engine", run_env=local_env)

            def swap_commands(data):
                first, second = data["node"]["game_actions"][:2]
                first["command"], second["command"] = second["command"], first["command"]

            def swap_labels(data):
                labels = data["node"]["game_state"]["choice_list"]
                labels[0], labels[1] = labels[1], labels[0]

            for mutate, expected in (
                (lambda b: b["recovery"]["snapshot"].pop("resyncs"), "Missing Steam replay fields: resyncs"),
                (lambda b: b["node"]["game_state"].update(map_node=[0, 0]), "First divergence at game map_node"),
                (lambda b: b["node"]["game_actions"].pop(), "First divergence at game engine inputs"),
                (lambda b: b["node"]["game_actions"].append(b["node"]["game_actions"][0]),
                 "First divergence at game engine inputs"),
                (swap_commands, "First divergence at game translation for opt 0"),
                (swap_labels, "First divergence at game choice_list index 0"),
                (lambda b: b["node"]["player_action"].update(action=1), "Recorded player action is not legal"),
            ):
                invalid = cwd / "invalid.json"
                modified_capture = json.loads(bundle.read_text(encoding="utf-8"))
                mutate(modified_capture)
                invalid.write_text(json.dumps(modified_capture), encoding="utf-8")
                call(command, "--repo", STEAM_REPO, "replay", invalid, node, error=expected)


if __name__ == "__main__":
    unittest.main()
