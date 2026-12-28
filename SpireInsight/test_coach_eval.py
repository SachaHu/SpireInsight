import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from . import coach_eval


class CoachEvalTests(unittest.TestCase):
    def run_cli(self, args):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            code = coach_eval.main(args)
        return code, output.getvalue()

    def test_default_list_excludes_holdout(self):
        code, output = self.run_cli(["--list"])
        self.assertEqual(code, 0)
        self.assertIn("slime-f4", output)
        self.assertNotIn("holdout-", output)
        code, output = self.run_cli(["--list", "--holdout"])
        self.assertEqual(code, 0)
        self.assertIn("holdout-7253", output)
        self.assertNotIn("slime-f4", output)

    def test_structural_checks_do_not_grade_strategy(self):
        self.assertTrue(coach_eval.reply_issues("  "))
        self.assertTrue(coach_eval.reply_issues("</｜DSML｜tool_calls>"))
        self.assertTrue(coach_eval.reply_issues('{"tool_calls":[]}'))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "answer.txt"
            # Deliberately wrong, but grammatical. The strategy review is explicit.
            path.write_text("暴走的胜率是41.26%。", encoding="utf8")
            code, output = self.run_cli(["slime-f4", "--reply", str(path)])
            self.assertEqual(code, 0)
            self.assertIn("待人工复核", output)

    def test_actual_empty_reply_takes_priority_over_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "answer.json"
            path.write_text(json.dumps({"actual": "", "out": {"answer": "本机解释"}}),
                            encoding="utf-8-sig")
            code, output = self.run_cli(["slime-f4", "--reply", str(path)])
            self.assertEqual(code, 1)
            self.assertIn("模型未给出可显示正文", output)
            self.assertNotIn("本机解释", output)

    def test_accept_saved_adaptor_answer(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "answer.json"
            path.write_text(json.dumps({"out": {"answer": "两条路线都不掉血。"}}),
                            encoding="utf8")
            self.assertEqual(coach_eval.read_reply(path), "两条路线都不掉血。")
