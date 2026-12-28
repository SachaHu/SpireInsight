"""Regression checks for observed baskets and first-battle comparison boundaries."""
import gzip
import json
import unittest

from . import coach, shop_course, timeline


class ShopCourseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace = timeline.timeline()
        cls.report = json.loads(gzip.decompress(coach.REPORT.read_bytes()))
        cls.cards = shop_course.build_cards(cls.trace, cls.report)

    def test_multichoice_shop_coverage(self):
        eligible = {
            str(node["index"])
            for node, row in zip(self.trace["nodes"], self.report["rows"], strict=True)
            if node["kind"] == "shop" and row["experiment"]["pairs"]
        }
        self.assertEqual(set(self.cards), eligible)
        self.assertEqual(len(eligible), 27)
        samples = [p for c in self.cards.values() for p in c["evidence"]["pairs"]]
        self.assertEqual(len(samples), 54)
        missing, = [p for p in samples if p["status"] == "missing_boundary"]
        self.assertIn("step_limit", missing["stops"])
        self.assertEqual(shop_course.build_cards(self.trace, {"checksum": "unknown"}), {})

    def test_order_comparison_and_spending_comparison_are_distinct(self):
        card = self.cards["19"]
        for pair in card["evidence"]["pairs"]:
            self.assertEqual(pair["status"], "same")
            self.assertEqual(pair["basket_a"], pair["basket_b"])
            self.assertEqual(pair["basket_a"]["gold"], 124)
            self.assertTrue({"Feel No Pain", "Infernal Blade"}.issubset(
                entry[0][0] for entry in pair["basket_a"]["deck"]
            ))
        for pair in card["evidence"]["leave"]["pairs"]:
            self.assertEqual(pair["a"]["basket"]["gold"], 124)
            self.assertEqual(pair["b"]["basket"]["gold"], 364)
            self.assertEqual(pair["status"], "different")
        self.assertIn("不支持外推整局胜负", card["text"])

    def test_first_battle_matches_both_ends(self):
        for card in self.cards.values():
            evidence = card["evidence"]
            nested = [evidence.get("leave", {}), *evidence.get("independent", [])]
            pairs = [*evidence["pairs"], *(p for e in nested for p in e.get("pairs", []))]
            for pair in pairs:
                battle = pair.get("battle")
                if battle:
                    self.assertEqual(battle["comparison"], shop_course._compare(battle["a"], battle["b"]))
        battle = self.cards["21"]["evidence"]["pairs"][0]["battle"]
        a, b = battle["a"], battle["b"]
        self.assertEqual(shop_course._compare(a, {**b, "stop": "step_limit"}),
                         {"status": "missing_boundary"})
        self.assertEqual(shop_course._compare(a, {**b, "begin": {**b["begin"], "floor": 99}}),
                         {"status": "encounter_mismatch"})
        self.assertEqual(shop_course._compare(a, {**b, "path": []}), {"status": "path_mismatch"})
        self.assertEqual(shop_course._compare(a, {**b, "end": {**b["end"], "kind": "other"}}),
                         {"status": "exit_mismatch"})


if __name__ == "__main__":
    unittest.main()
