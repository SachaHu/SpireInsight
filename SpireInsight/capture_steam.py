"""Opt-in campfire recorder for the isolated Steam Advisor 1.1.0 Python worker."""

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from .capture import FORMAT, ReplayError, Runtime, digest_file, read_json, replay, state_summary, write_json_new

ADVISOR_VERSION = "Steam Advisor 1.1.0"
ADVISOR_COMMIT = "0f65a8b180a90283f22385a427b6376059a967ca"
STEAM_ENGINE = "1.6.0+steam.1"
STEAM_RECOVERY = "advisor-mirror/steam-1.1.0"
SOURCE_FILES = {
    "python/sts_bridge/translate.py": "8fadddf07dc75fdd309e794b27508244c14c1a14f8281b230fd8036d0830a675",
    "python/sts_bridge/advisor.py": "d59c13fa753d760e8ed6d354ed7cff5dd2c97b2627806be73ab5ecca502ea1d4",
    "python/sts_bridge/estimate.py": "254d922b68512386c359689f794e65e60cd91515ea3b8a7cbac0dd689340fe8b",
}
REST_OPTIONS = ("rest", "smith", "lift", "toke", "dig", "recall")


def visible_message(msg):
    game = msg["game_state"]
    bridge = game["selfsts"]
    return {
        "character": game["class"],
        "act": game["act"],
        "floor": game["floor"],
        "ascension": game["ascension_level"],
        "hp": game["current_hp"],
        "max_hp": game["max_hp"],
        "map_node": list(bridge["node"]),
        "deck": [[card["id"], card["upgrades"], card.get("misc", 0)] for card in game["deck"]],
        "relics": [[relic["id"], relic["counter"]] for relic in game["relics"]],
        "potions": [potion["id"] for potion in game["potions"]],
        "rest_options": list(game["screen_state"]["rest_options"]),
        "choice_list": list(game["choice_list"]),
        "available_commands": sorted(msg["available_commands"]),
    }


def compare_visible_state(episode, runtime, game, game_actions):
    state = state_summary(episode)
    obs = episode.observation()
    vocab = runtime.native.vocab_names()
    current = [i for i, (_, _, flags) in enumerate(obs["map"][0]) if int(flags) & 2]
    if len(current) != 1 or current[0] >= 105:
        raise ReplayError("First divergence at game map_node: expected one current campfire coordinate")
    y, x = divmod(current[0], 7)
    expected = {field: state[field] for field in ("act", "floor", "hp", "max_hp")}
    expected.update(
        character="IRONCLAD",
        ascension=int(obs["scalars"][0, 41]),
        map_node=[x, y],
        deck=[[card["id"], card["upgrades"], card["misc"]] for card in state["deck"]],
        relics=[[vocab["relic"][row[0] - 1], row[1]] for row in state["relic_rows"]],
        potions=[vocab["potion"][row[1] - 1] if row[1] else "Potion Slot" for row in state["potion_rows"]],
        rest_options=[REST_OPTIONS[row[1] - 1] for row in state["option_rows"] if row[0] == 8 and row[9]],
    )
    for field, value in expected.items():
        if value != game[field]:
            raise ReplayError(f"First divergence at game {field}: mirror={value!r}, wire={game[field]!r}")
    # The wire announces a command class and ordered choices. The engine identifies each concrete option.
    labels = game["choice_list"]
    if "choose" not in game["available_commands"] or len(labels) != len(expected["rest_options"]):
        raise ReplayError("First divergence at game available choices")
    normalized_labels = [label.strip().casefold() for label in labels]
    if len(normalized_labels) != len(set(normalized_labels)):
        raise ReplayError("Duplicate labels in game choice_list")
    for index, label in enumerate(normalized_labels):
        if label in REST_OPTIONS and label != expected["rest_options"][index]:
            raise ReplayError(f"First divergence at game choice_list index {index}")
    label_check = "ordered built-in identifiers" if all(label in REST_OPTIONS for label in normalized_labels) else (
        "count and recognizable identifiers; localized labels retained"
    )
    moves = {(row["action"], row["input"]) for row in game_actions}
    if len(moves) != len(game_actions) or moves != {tuple(pair) for pair in state["legal_inputs"]}:
        raise ReplayError("First divergence at game engine inputs")
    if {row["action"] for row in game_actions if not row["masked"]} != set(state["mask"]):
        raise ReplayError("First divergence at game policy mask")
    from sts_bridge import translate
    if digest_file(translate.__file__) != SOURCE_FILES["python/sts_bridge/translate.py"]:
        raise ReplayError("Unexpected Steam Advisor command translator")
    for row in game_actions:
        command = translate.to_command(row["input"], "CAMPFIRE", {}, {})
        if row["override"] or row["command"] != command:
            raise ReplayError(f"First divergence at game translation for {row['input']}")
        if command.split()[0] not in game["available_commands"]:
            raise ReplayError(f"First divergence at game available command {command}")
    return {"matched_fields": list(expected), "game_commands": game["available_commands"],
            "game_choice_labels": labels, "game_choice_label_check": label_check,
            "mirrored_engine_inputs": state["legal_inputs"],
            "mirrored_policy_mask": state["mask"]}


def restore(runtime, recipe):
    if recipe["format"] != STEAM_RECOVERY or runtime.versions["engine"] != STEAM_ENGINE:
        raise ReplayError("Steam snapshot requires the Steam Advisor 1.1.0 native engine and estimate module")
    from sts_bridge import estimate

    if digest_file(estimate.__file__) != SOURCE_FILES["python/sts_bridge/estimate.py"]:
        raise ReplayError("Steam snapshot requires the Steam Advisor 1.1.0 estimate module")
    snap = recipe["snapshot"]
    expected = {"base", "actions", "human", "resyncs", "card_sets", "cut_sets", "overrides", "unseeded", "rng", "obs"}
    absent = sorted(expected - snap.keys())
    if absent:
        raise ReplayError(f"Missing Steam replay fields: {', '.join(absent)}")
    length = len(snap["actions"])
    if length != recipe["action_count"]:
        raise ReplayError("Truncated or extended Steam action prefix")
    for field in ("human", "resyncs", "card_sets", "cut_sets"):
        counts = [row[0] for row in snap[field]]
        limit = length + (field not in ("human", "cut_sets"))
        if counts != sorted(counts) or any(type(count) is not int or not 0 <= count < limit for count in counts):
            raise ReplayError(f"Invalid correction order or action index in {field}")
    runtime.native.set_rng_fix(recipe["rng_fix"])
    mirror = estimate.Mirror(recipe["config"], recipe["seed"])
    try:
        mirror.sync(snap)
    except (TypeError, ValueError, IndexError, KeyError, RuntimeError) as error:
        at = length if mirror.actions == [-1] else len(mirror.actions)
        raise ReplayError(f"Steam mirror divergence near prefix step {at}: {error}") from error
    if mirror.ep.done:
        raise ReplayError("Steam action prefix ended before the captured decision")
    return mirror.ep


def import_session(path, runtime):
    bundle = read_json(path)
    source = bundle["source"]
    if source["kind"] not in ("steam-game", "steam-protocol-fixture") or source["version"] != ADVISOR_VERSION:
        raise ReplayError("Expected a Steam Advisor 1.1.0 companion capture")
    action = bundle["node"]["player_action"]
    if len(bundle["recovery"]["snapshot"]["actions"])>10000:
        raise ReplayError("Steam input prefix is too long")
    if not action or action.get("ambiguity") or action.get("merged"):
        raise ReplayError("The companion capture has no confirmed player input")
    replay(bundle, bundle["node"]["id"], runtime)
    return bundle


def attach(repo, output, *, source_manifest=None):
    """Wrap the fork's recommendation and confirmed-click callbacks in the Python worker.

    A caller-provided manifest records installed build and mod file digests. With no
    manifest, the hook labels recordings as synthetic protocol fixtures.
    """
    from sts_bridge import advisor, estimate

    repo, output = Path(repo), Path(output)
    for relative, expected in SOURCE_FILES.items():
        if digest_file(repo / relative) != expected:
            raise ReplayError(f"Steam Advisor source differs from {ADVISOR_COMMIT} at {relative}")
    if any(digest_file(module.__file__) != SOURCE_FILES[f"python/sts_bridge/{module.__name__.split('.')[-1]}.py"]
           for module in (advisor, estimate)):
        raise ReplayError("Steam Advisor capture loaded an unexpected Python module")
    manifest = None if source_manifest is None else read_json(source_manifest)
    if manifest is not None:
        required = {"game", "modthespire", "basemod", "communicationmod", "advisor_jar"}
        if set(manifest) != required or any(
            set(entry) != {"version", "sha256"} or not isinstance(entry["version"], str)
            or len(entry["sha256"]) != 64 or any(c not in "0123456789abcdef" for c in entry["sha256"].lower())
            for entry in manifest.values()
        ):
            raise ReplayError("Steam capture manifest must contain the five named version and SHA-256 entries")
    output.mkdir(parents=True, exist_ok=True)
    factory, recommend, played = advisor.from_job, advisor.Advisor.recommend, advisor.Advisor.played
    if getattr(recommend, "_spireinsight", False):
        raise ReplayError("Steam capture is already attached")

    def capture_factory(job, net, link):
        obj = factory(job, net, link)
        if obj is None or net is None:
            return obj
        model_path = job.get("model")
        if model_path is None or Path(model_path).resolve() != (repo / "models" / "pi3c10").resolve():
            link.log("SpireInsight capture requires the Steam Advisor pi3c10 model directory")
            return obj
        try:
            obj._spireinsight_runtime = Runtime(repo, model_path, loaded_net=net)
        except Exception as error:  # keep the Advisor running if the capture cannot be initialized
            link.log(f"SpireInsight capture version check: {type(error).__name__}: {error}")
        return obj

    def capture_recommend(self, sh, msg, kind, cands, command, eng=None):
        rec = recommend(self, sh, msg, kind, cands, command, eng)
        self._spireinsight_pending = None
        runtime = getattr(self, "_spireinsight_runtime", None)
        if rec is None or runtime is None or kind != "CAMPFIRE" or msg["game_state"].get("screen_type") != "REST":
            return rec
        try:
            if runtime.versions["engine"] != STEAM_ENGINE:
                raise ReplayError(f"The live worker loaded engine {runtime.versions['engine']}, expected {STEAM_ENGINE}")
            state = state_summary(sh.env)
            game = visible_message(msg)
            game_actions = [
                {"action": action, "input": engine_input, "masked": bool(masked),
                 "override": bool(override), "command": command(engine_input)}
                for action, engine_input, masked, override in advisor.moves(sh, eng)
            ]
            compare_visible_state(sh.env, runtime, game, game_actions)
            policy = runtime.policy(sh.env)
            if rec["top"] != policy["preferred"]:
                raise ReplayError("Advisor recommendation differs from the campfire's greedy policy")
            candidate_p = {item["action"]: round(item["probability"], 4) for item in policy["candidates"]}
            if any(row["p"] != candidate_p[row["action"]] for row in rec["options"]):
                raise ReplayError("Full-precision policy rounds differently from Advisor options")
            snapshot = estimate.snapshot(sh, sh.rng_sets)
            bridge = msg["game_state"]["selfsts"]
            capture_time = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            self._spireinsight_pending = (rec, {
                "format": FORMAT,
                "source": {
                    "kind": "steam-game" if manifest else "steam-protocol-fixture",
                    "version": ADVISOR_VERSION,
                    "advisor_commit": ADVISOR_COMMIT,
                    "recorded_utc": capture_time,
                    "wire": {key: bridge.get(key) for key in ("version", "communication_mod", "language")},
                    "reported_installation": manifest,
                    "missing": [] if manifest else ["loaded_game_and_mod_manifest"],
                },
                "runtime": runtime.versions,
                "node": {
                    "id": f"act{state['act']}-floor{state['floor']}-decision{rec['decision']}",
                    "phase": "pre-action",
                    "decision": rec["decision"],
                    "character": game["character"],
                    "ascension": game["ascension"],
                    "goal": estimate.goal_of(sh.stop, sh.final_act),
                    "state": state,
                    "game_state": game,
                    "game_actions": game_actions,
                    "observation_digest": snapshot["obs"],
                    "policy": policy,
                    "player_action": None,
                    "async_values": None,
                },
                "recovery": {
                    "format": STEAM_RECOVERY,
                    "config": sh.cfg,
                    "seed": sh.seed_u64,
                    "action_count": len(sh.actions),
                    "rng_fix": runtime.native.rng_fix(),
                    "snapshot": snapshot,
                    "rng": snapshot["rng"],
                    "unseeded": snapshot["unseeded"],
                },
            })
        except Exception as error:  # a capture failure must leave the running game responsive
            print(f"SpireInsight capture: {type(error).__name__}: {error}", file=sys.stderr)
        return rec

    def capture_played(self, action, engine_input, label=None):
        pending = getattr(self, "_spireinsight_pending", None)
        inference = getattr(self, "_spire_inference", None)
        if (manifest and not inference) or (inference and
                (inference["merged"] or inference["matches"] != [engine_input])):
            pending = None
        if pending is not None and pending[0] is self.rec:
            rec, bundle = pending
            with self.lock:
                options = deepcopy(rec["options"])
                win_seconds = rec.get("win_seconds")
                queued = "win_job" in rec
            node = bundle["node"]
            node["record"] = getattr(self, "_spire_record", None)
            node["player_action"] = {"action": int(action), "input": engine_input, "label": label,
                                     "evidence": "advisor-inferred-confirmed-input"}
            node["async_values"] = {
                "state": "received" if win_seconds is not None else "pending" if queued else "not-started",
                "seconds": win_seconds,
                "options": [
                    {"action": row["action"], "win": row["win"], "samples": row["win_n"]}
                    for row in options if "win" in row
                ],
            }
            try:
                timestamp = bundle["source"]["recorded_utc"].replace(":", "")
                write_json_new(output / f"{timestamp}-{node['id']}.json", bundle)
            except (OSError, ValueError, TypeError) as error:
                print(f"SpireInsight capture save: {type(error).__name__}: {error}", file=sys.stderr)
        self._spireinsight_pending = None
        return played(self, action, engine_input, label)

    capture_recommend._spireinsight = True
    advisor.from_job = capture_factory
    advisor.Advisor.recommend = capture_recommend
    advisor.Advisor.played = capture_played


def protocol_fixture(repo, output):
    """Exercise the real agent, player-input inference and writer against the fork's fake game."""
    repo, output = Path(repo).resolve(), Path(output).resolve()
    sys.path.insert(0, str(repo / "python"))
    from sts_bridge import agent, seeds
    from sts_bridge.tests.fake_game import FakeGame

    captures = output / "captures"
    attach(repo, captures)

    class FixtureComplete(Exception):
        pass

    def click(game, command):
        if command.startswith("wait ") and game.ep.kind == "CAMPFIRE" and not game.human_inputs:
            return "opt 0"
        return None

    class CampfireGame(FakeGame):
        def current(self):
            if self.ep.kind == "CAMPFIRE" and not self.human_inputs:
                self.autoplay = False
            return super().current()

        def send(self, command):
            if any(captures.glob("*.json")):
                raise FixtureComplete
            super().send(command)

    game = CampfireGame(stop="none", final_act=True, mod=24, human=click)
    job = {
        "mode": "shadow",
        "seed": seeds.get_string(42),
        "seed_long": 42,
        "ascension": 20,
        "policy": "net",
        "model": str(repo / "models" / "pi3c10"),
        "fps": 60,
        "pause": 0,
        "out": str(output),
        "predict": False,
        "stop": "none",
        "final_act": True,
        "advisor": True,
        "advisor_win": False,
    }
    try:
        result = agent.run_shadow(job, game)
    except FixtureComplete:
        result = {"reason": "fixture stopped after the confirmed campfire click"}
    files = list(captures.glob("*.json"))
    if len(files) != 1 or not game.human_inputs:
        raise ReplayError(f"Protocol fixture did not produce a confirmed capture: {result!r}; {game.logs[-6:]!r}")
    print(files[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=protocol_fixture.__doc__)
    parser.add_argument("repo", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a fresh output directory for the protocol fixture")
    protocol_fixture(args.repo, args.output)
