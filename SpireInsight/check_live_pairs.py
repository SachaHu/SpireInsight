"""Replay local Steam disagreements through the panel without connecting to the game.

Run with private/steam-passive/.venv/Scripts/python.exe -X utf8 -m
SpireInsight.check_live_pairs [--require-pairs]. Only prints to stdout.
"""
import argparse
import base64
from queue import Queue
from collections import Counter
from contextlib import closing
import json
from statistics import median
import sys
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

from . import capture, capture_steam, journal, journal_view, live_explain, steam_branches
from .steam_setup import DEST

HOME = DEST / "steam-advisor"


def wire_index(needed):
    """Keep only relevant Chinese player states. Discard the hidden wire fields."""
    found = {}
    for path in sorted((HOME / "logs").glob("*/messages.ndjson")):
        with path.open("rb") as stream:
            for line in stream:
                if not line.endswith(b"\n"):
                    continue
                msg = json.loads(line).get("from_game")
                gs = (msg or {}).get("game_state")
                if not gs or (gs.get("selfsts") or {}).get("language") != "ZHS":
                    continue
                key = steam_branches.digest(journal.visible_state(msg))
                if key in needed and key not in found:
                    fields = ("class", "act", "floor", "current_hp", "max_hp", "gold", "relics",
                              "ascension_level", "room_type", "act_boss", "keys",
                              "potions", "deck", "screen_type", "screen_state", "map", "choice_list")
                    public = {k: gs[k] for k in fields if k in gs}
                    public["selfsts"] = {"language": "ZHS", "node": gs["selfsts"].get("node")}
                    if gs.get("combat_state"):
                        cs = gs["combat_state"]
                        public["combat_state"] = {k: cs[k] for k in ("hand", "player", "monsters", "turn")
                                                  if k in cs}
                    found[key] = {"game_state": public, "available_commands": msg.get("available_commands")}
    return found


def verified_episode(path, events, action, runtime):
    # Retain the actual root from the production verifier, after all checks and
    # its independent rollouts succeed. Do not reopen an unchecked snapshot.
    roots = []
    restore = capture_steam.restore

    def remember(*args, **kwargs):
        ep = restore(*args, **kwargs)
        roots.append((ep,args[1]))
        return ep

    with patch.object(capture_steam, "restore", remember):
        steam_branches.verify(path, events, action, runtime)
    root, = roots
    return root


def fingerprint(ep):
    return (capture.live_observation_digest(ep), capture.streams(ep), tuple(ep.inputs()),
            tuple(ep.engine_actions()), ep.deck())


def check_panel(obj, root, row, msg):
    ep, recipe = root
    snap = recipe["snapshot"]
    base = snap["base"]
    sh = SimpleNamespace(env=ep, observation=ep.observation, mask=lambda: ep.observation()["mask"][0],
                         actions=snap["actions"], cfg=recipe["config"], seed_u64=recipe["seed"],
                         rng_sets=snap["resyncs"], env_rng=ep.rng, card_sets=snap["card_sets"],
                         cut_sets=snap["cut_sets"], unseeded_overrides=snap["overrides"],
                         unmasked={j:(flag,x) for j,flag,x in snap["human"]},
                         base=tuple(base[k] for k in ("state","extras","hints")) if base else None,
                         adoptions=range(base["id"]) if base else (),
                         offset=row["decision"]-len(snap["actions"]))
    cands = [(o["action"], o["input"]) for o in row["candidates"]]
    legal = dict(ep.engine_actions())
    if any(legal.get(a) != x or not sh.mask()[a] for a, x in cands):
        raise AssertionError("candidate differs from restored legal action")
    before = fingerprint(ep)
    started = perf_counter()
    rec = obj.recommend(sh, msg, row["kind"], cands, lambda _: None)
    initial = (perf_counter()-started)*1000
    if obj._spire_future:
        obj._spire_future.result(timeout=3)
    elapsed = (perf_counter() - started) * 1000
    if (not rec or rec["top"] != row["top"] or rec["decision"] != row["decision"]
            or rec["free_kill"] != row["free_kill"]):
        raise AssertionError("recommendation changed")
    if before != fingerprint(ep):
        raise AssertionError("recommendation mutated source episode")
    lines = rec["lines"]
    if lines != obj.last["adv"]["lines"] or lines != obj._lines(rec) or len(lines) > 8:
        raise AssertionError("panel changed on refresh or overflowed")
    panel = ["".join(segment[0] for segment in line) for line in lines]
    paired = rec.get("paired")
    if paired:
        if not isinstance(paired["pairs"], list) or not paired["rows"]:
            raise AssertionError("missing paired evidence")
        for tag, value in paired["rows"]:
            if not any(line.startswith(tag) and value in line for line in panel):
                raise AssertionError("missing paired panel row")
    return initial, elapsed, panel, len(paired["pairs"]) if paired else None


def check_coach(session, replies, obj, root):
    """Exercise the real mirror, thread and chat framing with a strictly local transport."""
    from . import coach_api, game_coach
    ep,_ = root
    before = fingerprint(ep)
    rec = obj.rec
    a,b = [o['action'] for o in rec['paired']['options']]
    def request(settings,payload):
        if 'shared_cards' not in payload['messages'][0]['content']:
            raise AssertionError("missing combat instructions")
        if not any(m["role"]=="tool" for m in payload["messages"]):
            return dict(tool_calls=[
                dict(id="a",type="function",function=dict(name="compare_actions",arguments=json.dumps(dict(a=a,b=b)))),
                dict(id="b",type="function",function=dict(name="inspect_deck",arguments="{}"))])
        responses = [json.loads(m["content"]) for m in payload["messages"] if m["role"]=="tool"]
        if len(responses)!=2 or any(r.get("status")!="comparable" for r in responses):
            raise AssertionError("missing tool evidence")
        trace = responses[0]['trace']
        for side in ('a','b'):
            if sum(row['samples'] for row in trace[side])!=2:
                raise AssertionError('lost a sampled path')
        if any(k in json.dumps(trace) for k in ('draw_pile','seed','uuid','engine_actions')):
            raise AssertionError('private trace data')
        return dict(content="本地模拟验证通过")
    current = session.active.node
    with patch.object(coach_api,"config",return_value=(None,"unused","mock")),patch.object(coach_api,"_request",request):
        session.receive(game_coach.packet(current,1,"为什么？"))
        while True:
            tag,node,req,body = replies.get(timeout=6).split(" ")
            if req!="0":
                break
    if (tag!="@coach" or int(node)!=current or req!="1" or
            "本地模拟验证通过" not in base64.b64decode(body).decode("utf8")):
        raise AssertionError("unexpected chat response")
    if fingerprint(ep)!=before:
        raise AssertionError("chat changed source state")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-pairs", action="store_true")
    parser.add_argument("--coach",action="store_true",help="Test chat via mock transport only")
    args = parser.parse_args()
    sys.path.insert(0, str(HOME))
    import live  # Apply the worker's thread settings before loading the network.
    runtime = capture.Runtime(DEST, DEST / "models/pi3c10")
    if runtime.versions["engine"] != capture_steam.STEAM_ENGINE:
        parser.error("use the Steam Python environment")
    live_explain.install(live.advisor.Advisor)
    if args.coach:
        from . import game_coach,passive
        passive.install()
        session = game_coach.install(live.Live,live.advisor.Advisor)
        replies = Queue()
        session.send = replies.put
        counts_chat = 0
    cases = []
    for number, path in enumerate(sorted((HOME / "records").glob("*.ndjson")), 1):
        events, _ = journal_view.read_journal(path)
        if events[0].get("source_kind") != "steam-game":
            continue
        for action in events:
            if action.get("event") == "action" and action.get("branch_digest"):
                row = events[action["decision_seq"] - 1]
                cases.append((number, path, events, action, row, steam_branches.digest(row["visible"])))
    messages = wire_index({case[-1] for case in cases})
    counts = Counter(snapshots=len(cases), unmatched=0, rejected=0, checked=0, paired=0)
    timings, first = [], []
    with closing(live.advisor.Advisor(None, net=runtime.net, take=True)) as obj:
        obj._spireinsight_runtime = runtime
        for number, path, events, action, row, key in cases:
            marker = f"run {number} / seq {row['seq']}"
            if key not in messages:
                counts["unmatched"] += 1
                print(marker, "no matching wire")
                continue
            try:
                ep = verified_episode(path, events, action, runtime)
            except (ValueError, RuntimeError, OSError, KeyError, IndexError, TypeError, EOFError) as exc:
                counts["rejected"] += 1
                print(marker, "rejected", type(exc).__name__, str(exc)[:60])
                continue
            initial, elapsed, panel, pairs = check_panel(obj, ep, row, messages[key])
            if args.coach and pairs:
                check_coach(session,replies,obj,ep)
                counts_chat += 1
            counts["checked"] += 1
            counts["paired"] += int(pairs is not None)
            timings.append(elapsed)
            first.append(initial)
            print(marker, f"{initial:.2f} / {elapsed:.2f} ms", "pairs", pairs, " | ".join(panel))
    if args.coach:
        counts["mock_chat"] = counts_chat
        if counts_chat != counts["checked"] or not counts_chat:
            raise AssertionError("missing chat coverage")
    print(dict(counts))
    if not timings:
        raise SystemExit("no verified Steam snapshots available")
    print(f"initial median {median(first):.2f} ms, max {max(first):.2f} ms")
    print(f"refresh median {median(timings):.2f} ms, max {max(timings):.2f} ms")
    if args.require_pairs and not counts["paired"]:
        raise SystemExit("no paired recommendations produced")


if __name__ == "__main__":
    main()
