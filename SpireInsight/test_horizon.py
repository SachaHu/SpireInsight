import gzip
import json
import unittest

from . import horizon


class TestHorizon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace = json.loads((horizon.HERE / "timeline.json").read_bytes())
        cls.report = json.loads(gzip.decompress((horizon.HERE / "coach.json.gz").read_bytes()))
        cls.built = horizon.build(cls.trace, cls.report)
        cls.published = json.loads((horizon.HERE / "horizon.json").read_bytes())

    def test_published_rows_match_the_recorded_branches(self):
        self.assertEqual(self.published["trace_sha256"], self.report["trace_sha256"])
        self.assertEqual(self.published["rows"].keys(), self.built["rows"].keys())
        self.assertEqual(len(self.built["rows"]), 23)
        for index, row in self.published["rows"].items():
            with self.subTest(index=index):
                base = self.built["rows"][index]
                self.assertEqual(row["title"], base["title"])
                self.assertTrue(row["text"].startswith(base["text"]))
                self.assertEqual(row["caution"], base["caution"])
                self.assertEqual({k: v for k, v in row["evidence"].items() if k != "holdout"},
                                 base["evidence"])

    def test_route_stops_at_different_depths(self):
        evidence = self.built["rows"]["314"]["evidence"]
        self.assertEqual([p["hp_difference"] for p in evidence["pairs"]], [None] * 3)
        self.assertEqual(
            {(p["a"]["end"]["floor"], p["b"]["end"]["floor"]) for p in evidence["pairs"]},
            {(23, 24)},
        )
        self.assertEqual(evidence["floors"][0]["difference"]["hp"], [2, 2, 2])

    def test_same_floor_different_path_is_not_an_endpoint_pair(self):
        rows = self.built["rows"]
        self.assertEqual(sum(p["hp_difference"] is not None for row in rows.values()
                             for p in row["evidence"]["pairs"]), 57)
        for i in ("208", "249", "598"):
            for p in rows[i]["evidence"]["pairs"]:
                self.assertIsNone(p["hp_difference"])
                self.assertEqual(p["reason"], "路线不同或节点不明")

    def test_estimate_not_used_in_unstable_card_comparison(self):
        row = self.built["rows"]["71"]
        self.assertIn("-10、+21、-13", row["text"])
        self.assertNotIn("probability", row["evidence"])

    def test_holdout_preserves_counterexample(self):
        rows = self.published["rows"]
        actual = {int(i) for i, row in rows.items() if "holdout" in row["evidence"]}
        self.assertEqual(actual, set(horizon.HOLDOUT_STEPS))
        for index in actual:
            evidence = rows[str(index)]["evidence"]
            base = {p["seed"] for p in evidence["pairs"]}
            holdout = {p["seed"] for p in evidence["holdout"]["pairs"]}
            self.assertEqual(len(holdout), 3)
            self.assertFalse(base & holdout)
        self.assertEqual([p["hp_difference"] for p in rows["303"]["evidence"]["holdout"]["pairs"]],
                         [-18, -1, -3])
        self.assertEqual([p["hp_difference"] for p in rows["593"]["evidence"]["holdout"]["pairs"]],
                         [0, 0, -3])

    def test_report_identity_checks(self):
        with self.assertRaisesRegex(ValueError, "Trace hash mismatch"):
            horizon.build({}, self.report)
        with self.assertRaisesRegex(ValueError, "Report checksum mismatch"):
            horizon.build(self.trace, dict(self.report, checksum="bad"))


if __name__ == "__main__":
    unittest.main()
