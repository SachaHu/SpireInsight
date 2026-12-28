"""Local, observation-only journal for the Steam Advisor Python worker."""

from contextvars import ContextVar
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

from .capture import digest_file
from .capture_steam import ADVISOR_VERSION, SOURCE_FILES

FORMAT = "spireinsight/steam-advisor-journal/1"
SOURCES = ("steam-protocol-fixture", "steam-game")


def _pick(obj, fields):
    return {field: obj[field] for field in fields.split()
            if type(obj.get(field)) in (str, int, float, bool)}


def _rows(obj, key, fields):
    rows = obj.get(key)
    return [_pick(row, fields) for row in rows if isinstance(row, dict)] if isinstance(rows, list) else None


def visible_state(msg):
    """Select wire fields available at the decision, omitting hidden ordering and state."""
    game = msg.get("game_state") or {}
    bridge = game.get("selfsts") or {}
    combat = game.get("combat_state") or {}
    state = _pick(game, "class act floor ascension_level current_hp max_hp gold room_type screen_type act_boss")
    for key, fields in (("deck", "id name upgrades"), ("relics", "id name counter"), ("potions", "id name")):
        state[key] = _rows(game, key, fields)
    for key, source in (("choice_list", game), ("available_commands", msg)):
        values = source.get(key)
        state[key] = [value for value in values if isinstance(value, str)] if isinstance(values, list) else None
    node = bridge.get("node")
    if isinstance(node, list) and len(node) == 2 and all(type(item) is int for item in node):
        state["map_node"] = node
    if isinstance(game.get("keys"), dict):
        state["keys"] = _pick(game["keys"], "ruby emerald sapphire")
    screen = game.get("screen_state") or {}
    if game.get("screen_type") == "MAP":
        state["map_choices"] = _rows(screen, "next_nodes", "x y symbol")
        state.update(_pick(screen, "boss_available"))
    if game.get("screen_type") == "SHOP_SCREEN":
        state["shop"] = {
            **_pick(screen, "purge_available purge_cost"),
            **{key: _rows(screen, key, "id name price upgrades") for key in ("cards", "relics", "potions")},
        }
    if combat:
        monster_fields = "id name current_hp max_hp block is_gone"
        relics = state["relics"]
        if relics is not None and all(relic.get("id") != "Runic Dome" for relic in relics):
            monster_fields += " intent move_adjusted_damage move_hits"
        state["combat"] = {
            **_pick(combat, "turn"),
            "player": _pick(combat.get("player") or {}, "energy block"),
            "hand": _rows(combat, "hand", "id name upgrades cost"),
            "monsters": _rows(combat, "monsters", monster_fields),
        }
    return state


class _Journal:
    def __init__(self, output, source_kind):
        output.mkdir(parents=True, exist_ok=True)
        date = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.path = output / f"{date}-{uuid4().hex}.ndjson"
        self.source_kind = source_kind
        self.sequence = 0
        self.disabled = False
        self.pending = None
        self.ambiguous_offset = 0

    def emit(self, event, **details):
        if self.disabled:
            return
        try:
            record = {"event": event, "seq": self.sequence + 1,
                      "utc": datetime.now(timezone.utc).isoformat(), **details}
            line = json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n"
            with self.path.open("ab" if self.sequence else "xb") as stream:
                stream.write(line.encode("utf-8"))
            self.sequence += 1
            return self.sequence
        except Exception as error:
            self.disabled = True
            _warn(error)

    def start(self, job, link):
        self.pending = None
        self.ambiguous = Path(job["out"]) / "advisor_ambiguous.ndjson"
        self.ambiguous_offset = self.ambiguous.stat().st_size if self.ambiguous.is_file() else 0
        if not self.sequence:
            self.emit("run", format=FORMAT, source_kind=self.source_kind, advisor_version=ADVISOR_VERSION)
        initial = (getattr(link, "pending", None) or {}).get("game_state") or {}
        self.emit("segment", attached=bool(job.get("attach")),
                  initial_floor=initial.get("floor"), initial_act=initial.get("act"))

    def ambiguity(self):
        # The agent writes this sidecar immediately before its played callback.
        try:
            if not self.ambiguous.is_file():
                return None
            with self.ambiguous.open("rb") as stream:
                stream.seek(self.ambiguous_offset)
                lines = stream.readlines()
                self.ambiguous_offset = stream.tell()
            if lines:
                evidence = json.loads(lines[-1])
                return evidence.get("moves")
        except (ValueError, OSError) as error:
            _warn(error)


def _warn(error):
    try:
        print(f"SpireInsight journal: {type(error).__name__}", file=sys.stderr)
    except Exception:
        pass


def attach(repo, output, *, source_kind="steam-protocol-fixture"):
    """Install after capture_steam.attach. The live worker declares its source explicitly."""
    from sts_bridge import advisor, agent
    from . import steam_branches

    if source_kind not in SOURCES:
        raise ValueError("Unsupported Steam journal source")
    repo, output = Path(repo).resolve(), Path(output).resolve()
    if getattr(agent.run_shadow, "_spireinsight_journal", False):
        return
    try:
        advisor_path = "python/sts_bridge/advisor.py"
        expected = SOURCE_FILES[advisor_path]
        if any(digest_file(path) != expected for path in (repo / advisor_path, advisor.__file__)):
            raise ValueError("Unexpected Steam Advisor source")
        if Path(agent.__file__).resolve() != repo / "python/sts_bridge/agent.py":
            raise ValueError("Unexpected Steam agent module")
    except Exception as error:
        _warn(error)
        return

    active = ContextVar("spireinsight_steam_journal", default=None)
    run_shadow = agent.run_shadow
    recommend, played = advisor.Advisor.recommend, advisor.Advisor.played
    lost, found = advisor.Advisor.lost, advisor.Advisor.found

    def journal_run(job, link):
        if not job.get("advisor"):
            return run_shadow(job, link)
        journal = None
        try:
            journal = _Journal(output, source_kind)
            journal.start(job, link)
        except Exception as error:
            journal = None
            _warn(error)
        token = active.set(journal)
        try:
            result = run_shadow(job, link)
        except BaseException:
            if journal is not None:
                journal.emit("segment_end", status="interrupted")
            raise
        finally:
            active.reset(token)
        if journal is not None:
            try:
                outcome = result.get("outcome")
                terminal = result.get("ok") is True and outcome in ("VICTORY", "DEATH")
                journal.emit("segment_end", status="terminal" if terminal else "incomplete",
                             outcome=outcome if terminal else None,
                             decisions=result.get("decisions"))
            except Exception as error:
                _warn(error)
        return result

    def journal_recommend(self, sh, msg, kind, cands, command, eng=None):
        rec = recommend(self, sh, msg, kind, cands, command, eng)
        journal = active.get()
        if journal is not None and not journal.disabled:
            journal.pending = None
            self._spire_record = None
            journal.packet = None
            try:
                with self.lock:
                    options = [_pick(row, "action input label p detail") for row in rec["options"]] if rec else []
                    top = rec.get("top") if rec else None
                visible=visible_state(msg)
                decision = journal.emit("decision", kind=kind, visible=visible, options=options,
                                        explanation=rec.get("explanation",[]) if rec else [],
                                        decision=rec.get("decision") if rec else None, top=top,
                                        free_kill=bool(rec and rec.get("free_kill")),
                                        candidates=[{"action": int(action), "input": inp} for action, inp in cands])
                journal.pending = (rec, decision) if rec is not None and decision is not None else None
                if journal.pending is not None:
                    self._spire_record = {"journal": journal.path.name, "seq": decision}
                    if kind!='CAMPFIRE' and len(cands)>1:
                        journal.packet=steam_branches.remember(self,sh,visible)
            except Exception as error:
                _warn(error)
        return rec

    def journal_played(self, action, engine_input, label=None):
        with self.lock:
            if self.rec is not None:
                self.rec['_spire_played'] = True
        journal = active.get()
        if journal is not None and not journal.disabled:
            pending, journal.pending = journal.pending, None
            try:
                rec, decision = pending if pending and pending[0] is self.rec else (None, None)
                inference = getattr(self, "_spire_inference", None)
                sidecar = journal.ambiguity()
                merged = inference.get("merged") if inference is not None else None
                alternatives = inference.get("matches", []) if inference is not None and not merged else []
                ambiguity = alternatives if len(alternatives) > 1 else sidecar
                with self.lock:
                    estimates = [_pick(row, "action input win win_n") for row in rec["options"] if "win" in row] if rec else []
                    estimates_state = ("reported" if estimates else "pending" if rec and "win_job" in rec
                                       and "win_seconds" not in rec else "missing")
                    top = next((row for row in rec["options"] if row["action"] == rec["top"]), None) if rec else None
                    agreement = None
                    if top and not ambiguity and not merged:
                        agreement = top["action"] == action and top["input"] == engine_input
                branch_digest=None
                if agreement is False and journal.packet and inference and inference.get('matches')==[engine_input]:
                    try:
                        branch_digest=steam_branches.save(journal,decision,int(action),engine_input,journal.packet)
                    except Exception as error:
                        _warn(error)
                journal.emit("action", paired=rec.get("paired") if rec else None, decision_seq=decision, action=int(action), input=engine_input, label=label,
                             branch_digest=branch_digest,
                             agrees=agreement, estimates=estimates, estimates_state=estimates_state,
                             evidence="advisor-inferred-input", ambiguity=ambiguity, merged=merged,
                             merged_position=inference.get("position") if merged else None)
            except Exception as error:
                _warn(error)
        try:
            return played(self, action, engine_input, label)
        finally:
            vars(self).pop("_spire_inference", None)
            vars(self).pop("_spire_record", None)

    def journal_lost(self, why, tail=None):
        result = lost(self, why, tail)
        journal = active.get()
        if journal is not None:
            journal.pending = None
            journal.emit("tracking_lost")
        return result

    def journal_found(self):
        result = found(self)
        journal = active.get()
        if journal is not None:
            journal.emit("tracking_recovered")
        return result

    journal_run._spireinsight_journal = True
    agent.run_shadow = journal_run
    advisor.Advisor.recommend = journal_recommend
    advisor.Advisor.played = journal_played
    advisor.Advisor.lost = journal_lost
    advisor.Advisor.found = journal_found
