"""Offline tests for the Steam journal and its native protocol callback path."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from .capture import ROOT
from .journal import FORMAT, visible_state
from .journal_view import read_journal, render, teaching

STEAM_REPO = ROOT / "private" / "steam-advisor-1.1.0"
STEAM_RUNTIME = ROOT / "private" / "steam-runtime"
FIXTURE = """
from pathlib import Path
import sys
from unittest.mock import patch
from SpireInsight import capture_steam, journal

repo, output = map(Path, sys.argv[1:3])
scenario = sys.argv[3]
capture_attach = capture_steam.attach

class MergedComplete(Exception):
    pass

def install(repo, captures):
    capture_attach(repo, captures)
    if scenario == "blocked":
        (output / "journal").write_text("not a directory")
    journal.attach(repo, output / "journal")
    if scenario == "merged":
        from sts_bridge import advisor
        played = advisor.Advisor.played

        def supply_inference(self, action, engine_input, label=None):
            self._spire_inference = {"matches": [engine_input, "next"], "merged": True, "position": 0}
            played(self, action, engine_input, label)
            raise MergedComplete

        advisor.Advisor.played = supply_inference

with patch.object(capture_steam, "attach", side_effect=install):
    try:
        capture_steam.protocol_fixture(repo, output)
    except MergedComplete:
        pass
"""


class JournalTest(unittest.TestCase):
    def test_teaching_does_not_score_hidden_attacks_or_ambiguous_moves(self):
        raw={'game_state':dict(relics=[dict(id='Runic Dome')],combat_state=dict(turn=1,
            hand=[dict(id='Bash',name='痛击'),dict(id='Strike_R')],player=dict(energy=3,block=0),
            monsters=[dict(name='怪物',intent='ATTACK',move_hits=2,move_adjusted_damage=9)]))}
        row=dict(visible=visible_state(raw),kind='COMBAT',top=9,options=[dict(action=9,input='play 0 t0',p=.6),
                 dict(action=2,input='play 1 t0',label='<b>打击',p=.4)])
        text=teaching(row,None)
        self.assertIn('先施加易伤',text)
        self.assertIn('意图信息不全',text)
        self.assertNotIn('9 × 2',text)
        self.assertIn('&lt;b&gt;',text)
        raw['game_state']['relics']=[]
        row['visible']=visible_state(raw)
        self.assertIn('9 × 2',teaching(row,None))
        self.assertNotIn('推定操作的',teaching(row,dict(input='play 1 t0',merged=True)))

    def test_invalid_decision_link(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'broken.ndjson'
            lines=[dict(seq=1,event='run',source_kind='steam-protocol-fixture',format=FORMAT),
                   dict(seq=2,event='action',decision_seq=1)]
            path.write_text(''.join(json.dumps(line)+'\n' for line in lines))
            with self.assertRaisesRegex(ValueError,'前序决策'):
                read_journal(path)

    def run_fixture(self, output, scenario):
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(map(str, (ROOT, STEAM_RUNTIME))),
               "OPENBLAS_NUM_THREADS": "1"}
        process = subprocess.run([sys.executable, "-X", "utf8", "-c", FIXTURE,
                                  str(STEAM_REPO), str(output), scenario],
                                 cwd=output, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        return env, process.stderr

    def test_wire_allowlist_preserves_card_labels_but_excludes_hidden_state(self):
        result = visible_state({
            "available_commands": ["play"],
            "game_state": {
                "seed": 42, "rng": {"hidden": 3},
                "selfsts": {"node": [3, 6], "save": "path"},
                "class": "IRONCLAD", "current_hp": 10,
                "relics": [],
                "deck": [{"id": "Strike_R", "uuid": "private-id", "upgrades": 1}],
                "combat_state": {
                    "draw_pile": [{"id": "unordered"}],
                    "hand": [{"name": "打击", "uuid": "private-id", "cost": 1}],
                    "monsters": [{"intent": "ATTACK", "move_id": 7, "move_adjusted_damage": 9}],
                },
            },
        })
        self.assertEqual(result["map_node"], [3, 6])
        self.assertEqual(result["deck"], [{"id": "Strike_R", "upgrades": 1}])
        self.assertEqual(result["combat"]["hand"], [{"name": "打击", "cost": 1}])
        self.assertEqual(result["combat"]["monsters"], [{"intent": "ATTACK", "move_adjusted_damage": 9}])
        self.assertNotIn("draw_pile", result["combat"])
        self.assertNotIn("seed", result)
        self.assertNotIn("rng", result)
        obscured = visible_state({"game_state": {"relics": [{"id": "Runic Dome"}], "combat_state": {
            "monsters": [{"name": "Cultist", "intent": "ATTACK", "move_adjusted_damage": 9}],
        }}})
        self.assertEqual(obscured["combat"]["monsters"], [{"name": "Cultist"}])

    def test_disagreement_reader_requires_exact_input_and_unique_inference(self):
        from .journal_view import _reading_list
        row=dict(seq=7,visible=dict(act=1,floor=3,current_hp=15,gold=9),kind='SHOP',free_kill=False,
                 top=1,options=[dict(action=1,input='buy',label='<buy>'),dict(action=2,input='leave')])
        action=dict(action=2,input='leave',agrees=False)
        html=_reading_list([row,dict(row,seq=9)],{7:action,9:dict(action,branch_digest='recorded')})
        self.assertIn('#event-9',html)
        self.assertNotIn('#event-7',html)
        self.assertIn('&lt;buy&gt;',html)
        for change in (dict(merged=True),dict(ambiguity=['x','y']),dict(input='unknown'),dict(agrees=None)):
            self.assertNotIn('#event-',_reading_list([row],{7:{**action,**change}}))

    def test_html_handles_disagreement_missing_results_and_untrusted_text(self):
        events = [
            {"seq": 1, "event": "run", "format": FORMAT, "source_kind": "steam-protocol-fixture"},
            {"seq": 2, "event": "segment"},
            {"seq": 3, "event": "decision", "kind": "MAP", "decision": 4, "top": 9, "free_kill": False,
             "visible": {"act": 1, "floor": 2, "current_hp": 6, "deck": []},
             "options": [{"action": 9, "input": "x", "label": "<script>alert(1)</script>", "p": 0.6}]},
            {"seq": 4, "event": "action", "decision_seq": 3, "agrees": False,
             "input": "y", "estimates_state": "pending"},
            {"seq": 5, "event": "action", "decision_seq": None, "input": "z",
             "agrees": False, "ambiguity": ["x", "z"]},
            {"seq": 6, "event": "action", "decision_seq": None, "input": "next",
             "agrees": False, "merged": True, "merged_position": 1},
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.ndjson"
            path.write_text("".join(json.dumps(row) + "\n" for row in events) + '{"event":', encoding="utf-8")
            records, warnings = read_journal(path)
        html = render(records, warnings)
        for label in ("协议测试替身", "缺少已确认终局", "观察最低 6", "分歧 1", "无关联建议的操作 2",
                      "推定存在多解", "合并上报中的第 2 步", "末行未完整写入", "&lt;script&gt;",
                      "行动前可见信息", "仍在等待"):
            self.assertIn(label, html)
        self.assertNotIn("<script>", html)

    @unittest.skipUnless((STEAM_REPO / "python/sts_bridge/advisor.py").is_file() and
                         (STEAM_RUNTIME / "sts_env").is_dir(), "Steam 1.1.0 local fixture unavailable")
    def test_native_protocol_records_pre_action_state_and_inferred_click(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            env, stderr = self.run_fixture(output, "normal")
            paths = list((output / "journal").glob("*.ndjson"))
            self.assertEqual(len(paths), 1, stderr)
            records, warnings = read_journal(paths[0])
            companion, = (output / "captures").glob("*.json")
            bundle = json.loads(companion.read_text(encoding="utf-8"))
            report = paths[0].with_suffix(".html")
            command = [sys.executable, "-X", "utf8", "-m", "SpireInsight.journal_view", str(paths[0])]
            written = subprocess.run(command, cwd=output, env=env, capture_output=True, timeout=15)
            self.assertEqual(written.returncode, 0, written.stderr)
            rejected = subprocess.run(command, cwd=output, env=env, capture_output=True, timeout=15)
            self.assertEqual(rejected.returncode, 2)
            self.assertIn("与建议分歧", report.read_text(encoding="utf-8"))

        self.assertEqual(warnings, [])
        self.assertEqual(records[0]["source_kind"], "steam-protocol-fixture")
        action, = [row for row in records if row["event"] == "action"]
        decision = records[action["decision_seq"] - 1]
        self.assertEqual(bundle["node"]["record"], {"journal": paths[0].name, "seq": decision["seq"]})
        self.assertEqual(decision["kind"], "CAMPFIRE")
        self.assertEqual(decision["decision"], bundle["node"]["decision"])
        self.assertEqual(decision["visible"]["current_hp"], 73)
        self.assertEqual(decision["visible"]["max_hp"], 75)
        self.assertEqual(decision["top"], 208)
        self.assertEqual(action["action"], bundle["node"]["player_action"]["action"])
        self.assertFalse(action["agrees"])
        self.assertEqual(records[-1]["status"], "interrupted")

    @unittest.skipUnless((STEAM_REPO / "python/sts_bridge/advisor.py").is_file() and
                         (STEAM_RUNTIME / "sts_env").is_dir(), "Steam 1.1.0 local fixture unavailable")
    def test_merged_action_is_journaled_and_write_failure_leaves_capture_intact(self):
        for scenario in ("merged", "blocked"):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as directory:
                output = Path(directory)
                _, stderr = self.run_fixture(output, scenario)
                if scenario == "blocked":
                    companion, = (output / "captures").glob("*.json")
                    self.assertTrue(companion.is_file())
                    self.assertIn("SpireInsight journal:", stderr)
                    continue
                self.assertEqual(list((output / "captures").glob("*.json")), [])
                path, = (output / "journal").glob("*.ndjson")
                records, _ = read_journal(path)
                action, = [row for row in records if row["event"] == "action"]
                self.assertTrue(action["merged"])
                self.assertEqual(action["merged_position"], 0)
                self.assertIsNone(action["agrees"])
                self.assertIn("分歧 0", render(records))


if __name__ == "__main__":
    unittest.main()
