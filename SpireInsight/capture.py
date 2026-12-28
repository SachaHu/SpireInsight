"""Import a decision, reconstruct it in a fresh process and run an isolated intervention."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from importlib.metadata import version

ROOT = Path(__file__).resolve().parents[1]
FORMAT = "spireinsight.replay/v1"
PROBABILITY_TOLERANCE = 1e-6
LOGIT_TOLERANCE = 1e-5


class ReplayError(ValueError):
    pass


def digest_file(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json_new(path, data):
    # Serialize before opening the destination so a schema error cannot leave a partial record.
    encoded = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    with Path(path).open("x", encoding="utf-8") as output:
        output.write(encoded + "\n")


def integer(value):
    return type(value) is int


class Runtime:
    def __init__(self, repo, model, loaded_net=None):
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
        repo = Path(repo).resolve()
        sys.path.insert(0, str(repo / "python"))
        import numpy as np
        from sts_bridge import net
        from sts_env import _native

        self.np = np
        self.native = _native
        self.episode = _native.EnvEpisode
        self.greedy = net.greedy_action
        model = Path(model).resolve()
        self.versions = {
            "engine": version("self-sts-engine"),
            "engine_sha256": digest_file(_native.__file__),
            "numpy": np.__version__,
            "policy_code_sha256": digest_file(net.__file__),
            "model": model.name,
            "model_sha256": digest_file(model / "agent.npz"),
            "model_metadata_sha256": digest_file(model / "agent.json"),
        }
        self.net = net.Net.load(model) if loaded_net is None else loaded_net

    def policy(self, env):
        obs = env.observation()
        mask = obs["mask"].reshape(-1).astype(bool)
        legal = self.np.flatnonzero(mask)
        if len(legal) == 0:
            raise ReplayError("Policy mask is empty")
        logits = self.net.logits(obs)
        scores = logits[legal].astype(float)
        weights = self.np.exp(scores - scores.max())
        return {
            "mode": "greedy",
            "preferred": int(self.greedy(logits)),
            "candidates": [
                {"action": int(action), "logit": float(score), "probability": float(probability)}
                for action, score, probability in zip(legal, scores, weights / weights.sum(), strict=True)
            ],
        }


def observation_digest(obs):
    """Same digest as the 1.8.1 mirror, used for local per-step checkpoints."""
    digest = hashlib.blake2b(digest_size=16)
    for key, values in sorted(obs.items()):
        digest.update(key.encode())
        digest.update(str(values.dtype).encode())
        digest.update(values.tobytes(order="C"))
    return digest.hexdigest()


def live_observation_digest(env):
    return observation_digest(env.observation())


def state_summary(env):
    obs = env.observation()
    kind, schema, act, floor, hp, max_hp = map(int, obs["scalars"][0, :6])
    return {
        "kind": kind,
        "schema": schema,
        "act": act,
        "floor": floor,
        "hp": hp,
        "max_hp": max_hp,
        "deck": env.deck(),
        "relic_rows": [row.tolist() for row in obs["relics"][0] if row[0]],
        "potion_rows": [row.tolist() for row in obs["potions"][0] if row[0]],
        "option_rows": [row.tolist() for row in obs["options"][0] if row[0]],
        "legal_inputs": [list(pair) for pair in env.engine_actions()],
        "mask": obs["mask"].reshape(-1).nonzero()[0].tolist(),
    }


def streams(env):
    return {key: list(values) for key, values in env.rng().items()}


def validate_versions(expected, runtime):
    for key, actual in runtime.versions.items():
        if expected.get(key) != actual:
            raise ReplayError(f"Version mismatch at {key}: capture={expected.get(key)!r}, loaded={actual!r}")


def play_prefix(runtime, recipe, record_checkpoints=False):
    actions = recipe["actions"]
    expected_steps = recipe["action_count"]
    if not isinstance(actions, list) or not integer(expected_steps) or expected_steps != len(actions):
        raise ReplayError("Truncated or extended action prefix: action_count differs from actions")
    checks = recipe.get("checkpoints")
    if checks is not None and len(checks) != len(actions) + 1:
        raise ReplayError("Truncated checkpoint list: expected a checkpoint before and after every action")
    checkpoints = []
    episode = runtime.episode(recipe["config"], recipe["seed"])
    for count in range(len(actions) + 1):
        if episode.done:
            raise ReplayError(f"Prefix ended or truncated at step {count}, before the captured decision")
        if checks is not None or record_checkpoints:
            digest = live_observation_digest(episode)
            if checks is not None and checks[count] != digest:
                raise ReplayError(f"First divergence at prefix step {count}: observation digest")
            if record_checkpoints:
                checkpoints.append(digest)
        if count == len(actions):
            break
        action = actions[count]
        if not integer(action) or action not in episode.observation()["mask"].reshape(-1).nonzero()[0]:
            raise ReplayError(f"Illegal action {action!r} at prefix step {count}")
        episode.step(action)
    return episode, checkpoints


def compare_policy(saved, current):
    if saved["mode"] != current["mode"]:
        raise ReplayError("First divergence at decision policy mode")
    if saved["preferred"] != current["preferred"]:
        raise ReplayError("First divergence at decision preferred action")
    left, right = saved["candidates"], current["candidates"]
    if [row["action"] for row in left] != [row["action"] for row in right]:
        raise ReplayError("First divergence at decision policy candidate actions")
    maxima = {}
    for field, tolerance in (("logit", LOGIT_TOLERANCE), ("probability", PROBABILITY_TOLERANCE)):
        if any(not math.isfinite(row[field]) for row in left):
            raise ReplayError(f"Invalid non-finite reference policy {field}")
        maxima[field] = max(abs(x[field] - y[field]) for x, y in zip(left, right, strict=True))
        if maxima[field] > tolerance:
            raise ReplayError(f"First divergence at decision policy {field}: absolute error {maxima[field]:.9g}")
    return maxima


def import_experiment(path, runtime):
    data = read_json(path)
    for field in ("engine", "model", "numpy"):
        if data[field] != runtime.versions[field]:
            raise ReplayError(f"Experiment version mismatch at {field}: {data[field]!r}")
    recipe = {
        "format": "seeded-actions/v1",
        "config": data["config"],
        "seed": data["seed"],
        "action_count": len(data["prefix"]),
        "actions": data["prefix"],
    }
    episode, recipe["checkpoints"] = play_prefix(runtime, recipe, record_checkpoints=True)
    state = state_summary(episode)
    if data["state"] != list(map(int, episode.observation()["scalars"][0, :6])) or data["deck"] != state["deck"]:
        raise ReplayError("Experiment capture disagrees with original state scalars or ordered deck")
    policy = runtime.policy(episode)
    for hp in (state["hp"], 40, 41):
        trial = episode.copy()
        trial.set_hp(hp)
        measured = runtime.policy(trial)
        probabilities = {row["action"]: row["probability"] for row in measured["candidates"]}
        preferred, rest, smith = data["sweep"][str(hp)]
        if preferred != measured["preferred"] or any(
            abs(probabilities[action] - expected) > PROBABILITY_TOLERANCE
            for action, expected in ((207, rest), (208, smith))
        ):
            raise ReplayError(f"Experiment capture disagrees with original policy at {hp} HP")
    return {
        "format": FORMAT,
        "source": {
            "kind": "offline-simulator",
            "version": "Apotheosis 1.8.1",
            "reference_file": Path(path).name,
            "reference_sha256": digest_file(path),
            "reference_fields": ["state_scalars", "ordered_deck", "preferred_action", "rest_smith_probabilities"],
            "missing": ["real_game_state", "real_player_action", "async_values", "source_capture_time"],
        },
        "runtime": runtime.versions,
        "node": {
            "id": "act1-floor7-campfire",
            "phase": "pre-action",
            "character": "IRONCLAD",
            "ascension": 20,
            "goal": "heart",
            "state": state,
            "observation_digest": live_observation_digest(episode),
            "policy": policy,
            "player_action": None,
            "async_values": None,
        },
        "recovery": {**recipe, "rng": streams(episode), "unseeded": episode.unseeded()["count"]},
    }


def replay(bundle, node_id, runtime):
    if bundle.get("format") != FORMAT:
        raise ReplayError(f"Unsupported replay format {bundle.get('format')!r}")
    validate_versions(bundle["runtime"], runtime)
    node = bundle["node"]
    if node["id"] != node_id:
        raise ReplayError(f"Node {node_id!r} is absent from the replay package")
    recipe = bundle["recovery"]
    if recipe["format"] == "seeded-actions/v1":
        if "checkpoints" not in recipe:
            raise ReplayError("Missing prefix checkpoints")
        episode, _ = play_prefix(runtime, recipe)
    elif recipe["format"].startswith("advisor-mirror/"):
        from .capture_steam import restore

        episode = restore(runtime, recipe)
    else:
        raise ReplayError(f"Unsupported recovery format {recipe['format']!r}")
    if recipe["rng"] != streams(episode) or recipe["unseeded"] != episode.unseeded()["count"]:
        raise ReplayError("First divergence at decision RNG streams or unseeded draws")
    state = state_summary(episode)
    for key, expected in node["state"].items():
        if state.get(key) != expected:
            raise ReplayError(f"First divergence at decision state.{key}")
    if live_observation_digest(episode) != node["observation_digest"]:
        raise ReplayError("First divergence at decision observation digest")
    policy = runtime.policy(episode)
    maxima = compare_policy(node["policy"], policy)
    comparison = None
    if recipe["format"].startswith("advisor-mirror/"):
        from .capture_steam import compare_visible_state

        comparison = compare_visible_state(episode, runtime, node["game_state"], node["game_actions"])
        chosen = node["player_action"]
        if chosen and not any(
            action["action"] == chosen["action"] and action["input"] == chosen["input"]
            for action in node["game_actions"]
        ):
            raise ReplayError("Recorded player action is not legal at the captured decision")
    return episode, {
        "node": node_id,
        "source": bundle["source"]["kind"],
        "state": state,
        "policy": policy,
        "player_action": node["player_action"],
        "async_values": node["async_values"],
        "first_divergence": None,
        "maximum_error": maxima,
        "tolerance": {"probability": PROBABILITY_TOLERANCE, "logit": LOGIT_TOLERANCE},
        **({"game_state_comparison": comparison} if comparison is not None else {}),
    }


def continue_policy(env, runtime, forced_action, max_steps):
    actions = []
    cutoff = "step_limit"
    floor = None
    hp = None
    for step in range(max_steps):
        obs = env.observation()
        floor = int(obs["scalars"][0, 3])
        action = forced_action if step == 0 and forced_action is not None else runtime.policy(env)["preferred"]
        if action not in obs["mask"].reshape(-1).nonzero()[0]:
            raise ReplayError(f"Illegal forced action {action} at continuation step {step}")
        actions.append(action)
        if env.step(action):
            cutoff = "engine_truncation" if env.truncated else "terminal" if env.terminal else "engine_rule_end"
            break
    else:
        floor, hp = map(int, env.observation()["scalars"][0, 3:5])
    return {
        "actions": actions,
        "stop": cutoff,
        "terminal": env.terminal,
        "floor": floor,
        "hp": hp,
    }


def intervene(env, runtime, hp, world, forced_action, max_steps):
    before = live_observation_digest(env), streams(env), env.deck(), runtime.policy(env)
    max_hp = int(env.observation()["scalars"][0, 5])
    if not 1 <= hp <= max_hp:
        raise ReplayError(f"HP must be between 1 and {max_hp}")
    if not 1 <= max_steps or not 0 <= world < 2**64:
        raise ReplayError("Steps must be positive and the world must be an unsigned 64-bit integer")
    edited = env.copy()
    edited.set_hp(hp)
    modified_policy = runtime.policy(edited)
    branches = {}
    for name, source in (("original", env), ("modified", edited)):
        branch = source.copy()
        branch.determinize(world)
        branches[name] = continue_policy(branch, runtime, forced_action, max_steps)
    after = live_observation_digest(env), streams(env), env.deck(), runtime.policy(env)
    if before != after:
        raise ReplayError("The intervention changed the original decision")
    return {
        "intervention": {
            "hp": hp,
            "world": world,
            "forced_action": forced_action,
            "max_steps": max_steps,
            "sample_count": 1,
            "continuation_policy": "greedy",
        },
        "original_policy": before[3],
        "modified_policy": modified_policy,
        "branches": branches,
        "original_unchanged": True,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    default_repo = ROOT / "Apotheosis-1.8.1"
    parser.add_argument("--repo", type=Path, default=default_repo, help="Apotheosis source directory")
    parser.add_argument("--model", type=Path, help="Model directory (defaults to <repo>/models/pi3c10)")
    commands = parser.add_subparsers(dest="command", required=True)
    load = commands.add_parser("import")
    load.add_argument("input", type=Path)
    load.add_argument("output", type=Path)
    load.add_argument("--source", choices=("experiment", "steam"), default="experiment")
    for command in ("replay", "intervene"):
        step = commands.add_parser(command)
        step.add_argument("bundle", type=Path)
        step.add_argument("node")
        if command == "intervene":
            step.add_argument("--hp", type=int, required=True)
            step.add_argument("--world", type=int, required=True)
            step.add_argument("--force", type=int)
            step.add_argument("--steps", type=int, default=1)
    args = parser.parse_args(argv)
    try:
        runtime = Runtime(args.repo, args.model or args.repo / "models" / "pi3c10")
        if args.command == "import":
            if args.source == "steam":
                from .capture_steam import import_session

                bundle = import_session(args.input, runtime)
            else:
                bundle = import_experiment(args.input, runtime)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_json_new(args.output, bundle)
            result = {"node": bundle["node"]["id"], "bundle": str(args.output), "source": bundle["source"]}
        else:
            episode, result = replay(read_json(args.bundle), args.node, runtime)
            if args.command == "intervene":
                result = {"node": args.node, **intervene(episode, runtime, args.hp, args.world, args.force, args.steps)}
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except (KeyError, IndexError, TypeError, ValueError, OSError, RuntimeError) as error:
        print(f"Capture error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
